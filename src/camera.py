from __future__ import annotations

import logging
import platform
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2

logger = logging.getLogger("iot_webcam_gdrive.camera")

_BACKEND_MAP: dict[str, tuple[str, int | None]] = {
    "msmf": ("CAP_MSMF", getattr(cv2, "CAP_MSMF", None)),
    "dshow": ("CAP_DSHOW", getattr(cv2, "CAP_DSHOW", None)),
    "default": ("CAP_ANY", None),
}


class CameraError(Exception):
    pass


class WebcamCapturer:
    def __init__(
        self,
        camera_index: int = 0,
        camera_backend: str = "auto",
        output_dir: Path = Path("captures"),
        image_prefix: str = "webcam",
        image_quality: int = 90,
        warmup_frames: int = 15,
        warmup_delay: float = 0.08,
        dark_frame_threshold: float = 5.0,
        max_read_retries: int = 10,
        retry_delay: float = 0.15,
        probe_fallback_indices: bool = True,
    ) -> None:
        self.camera_index = camera_index
        self.camera_backend = camera_backend.strip().lower() or "auto"
        self.output_dir = output_dir
        self.image_prefix = image_prefix
        self.image_quality = image_quality
        self.warmup_frames = warmup_frames
        self.warmup_delay = warmup_delay
        self.dark_frame_threshold = dark_frame_threshold
        self.max_read_retries = max_read_retries
        self.retry_delay = retry_delay
        self.probe_fallback_indices = probe_fallback_indices

        # Simpan kombinasi (index, backend) terakhir yang berhasil dipakai
        self._last_working: tuple[int, str] | None = None

    def _get_backend_candidates(self) -> list[str]:
        if self.camera_backend != "auto":
            if self.camera_backend in _BACKEND_MAP:
                return [self.camera_backend]
            return ["default"]

        if platform.system() == "Windows":
            # Di Windows, CAP_MSMF dicoba duluan karena CAP_DSHOW sering menghasilkan frame hitam
            return ["msmf", "dshow", "default"]

        return ["default"]

    def _get_index_candidates(self) -> list[int]:
        indices = [self.camera_index]
        if self.probe_fallback_indices:
            for idx in (0, 1, 2):
                if idx not in indices:
                    indices.append(idx)
        return indices

    def _build_attempt_plan(self) -> list[tuple[int, str]]:
        backends = self._get_backend_candidates()
        indices = self._get_index_candidates()

        plan: list[tuple[int, str]] = []
        if self._last_working is not None:
            plan.append(self._last_working)

        for idx in indices:
            for backend in backends:
                pair = (idx, backend)
                if pair not in plan:
                    plan.append(pair)
        return plan

    def _open_capture(self, camera_index: int, backend_key: str) -> cv2.VideoCapture:
        _, backend_flag = _BACKEND_MAP.get(backend_key, ("CAP_ANY", None))
        if backend_flag is not None:
            return cv2.VideoCapture(camera_index, backend_flag)
        return cv2.VideoCapture(camera_index)

    def _read_valid_frame(
        self, camera_index: int, backend_key: str
    ) -> tuple[Any | None, float, str]:
        backend_label, _ = _BACKEND_MAP.get(backend_key, ("CAP_ANY", None))
        cap = self._open_capture(camera_index, backend_key)

        try:
            if not cap.isOpened():
                return None, 0.0, f"tidak dapat dibuka ({backend_label}, indeks {camera_index})"

            # Warm-up agar eksposur kamera sempat menyesuaikan cahaya
            for _ in range(self.warmup_frames):
                cap.read()
                if self.warmup_delay > 0:
                    time.sleep(self.warmup_delay)

            last_mean = 0.0
            got_any_frame = False

            for attempt in range(1, self.max_read_retries + 1):
                ret, frame = cap.read()
                if not ret or frame is None or frame.size == 0:
                    if self.retry_delay > 0:
                        time.sleep(self.retry_delay)
                    continue

                got_any_frame = True
                last_mean = float(frame.mean())
                if last_mean > self.dark_frame_threshold:
                    return frame, last_mean, ""

                logger.debug(
                    "Frame masih gelap (mean=%.2f <= %.2f) pada %s indeks %d (percobaan %d/%d).",
                    last_mean,
                    self.dark_frame_threshold,
                    backend_label,
                    camera_index,
                    attempt,
                    self.max_read_retries,
                )
                if self.retry_delay > 0:
                    time.sleep(self.retry_delay)

            if not got_any_frame:
                return (
                    None,
                    0.0,
                    f"gagal membaca frame ({backend_label}, indeks {camera_index})",
                )

            return (
                None,
                last_mean,
                (
                    f"frame hitam/terlalu gelap (mean={last_mean:.2f} <= "
                    f"{self.dark_frame_threshold:.2f}, {backend_label}, indeks {camera_index})"
                ),
            )
        finally:
            cap.release()

    def capture(self) -> Path:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        attempt_plan = self._build_attempt_plan()
        failure_reasons: list[str] = []

        selected_frame = None
        selected_mean = 0.0
        selected_pair: tuple[int, str] | None = None

        for idx, backend_key in attempt_plan:
            backend_label, _ = _BACKEND_MAP.get(backend_key, ("CAP_ANY", None))
            logger.debug("Mencoba kamera indeks %d dengan backend %s...", idx, backend_label)

            frame, mean_val, reason = self._read_valid_frame(idx, backend_key)
            if frame is not None:
                selected_frame = frame
                selected_mean = mean_val
                selected_pair = (idx, backend_key)
                break

            failure_reasons.append(reason)
            logger.warning("Percobaan kamera gagal: %s. Mencoba fallback berikutnya...", reason)

        if selected_frame is None or selected_pair is None:
            detail = "; ".join(failure_reasons)
            raise CameraError(
                "Tidak berhasil mendapatkan frame gambar yang valid dari webcam. "
                f"Detail percobaan: {detail}. "
                "Pastikan kamera tidak sedang dipakai aplikasi lain, lensa tidak tertutup, "
                "dan izin kamera Windows aktif."
            )

        used_index, used_backend = selected_pair
        used_backend_label, _ = _BACKEND_MAP.get(used_backend, ("CAP_ANY", None))
        if self._last_working != selected_pair:
            if used_index != self.camera_index:
                logger.info(
                    "Fallback kamera aktif: menggunakan indeks %d (%s).",
                    used_index,
                    used_backend_label,
                )
            self._last_working = selected_pair

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{self.image_prefix}_{timestamp}.jpg"
        output_path = self.output_dir / filename

        encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), self.image_quality]
        saved = cv2.imwrite(str(output_path), selected_frame, encode_params)
        if not saved or not output_path.exists():
            raise CameraError(f"Gagal menyimpan gambar hasil tangkapan ke '{output_path}'.")

        file_size_kb = output_path.stat().st_size / 1024
        height, width = selected_frame.shape[:2]
        logger.info(
            "Gambar berhasil diambil: %s (%dx%d, %.1f KB, kecerahan rata-rata: %.1f, backend: %s, indeks: %d)",
            output_path.name,
            width,
            height,
            file_size_kb,
            selected_mean,
            used_backend_label,
            used_index,
        )
        return output_path
