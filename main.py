from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from src.camera import CameraError, WebcamCapturer
from src.config import AppConfig, load_config
from src.drive_uploader import (
    DriveAuthError,
    DriveNetworkError,
    DriveUploadError,
    GoogleDriveUploader,
)
from src.logger import setup_logging


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Mengambil gambar dari webcam secara berkala dan mengunggahnya "
            "otomatis ke folder tujuan di Google Drive."
        )
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Interval pengambilan gambar dalam detik (override CAPTURE_INTERVAL_SECONDS, default: 300).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Ambil dan unggah gambar satu kali saja lalu berhenti (untuk uji coba cepat).",
    )
    parser.add_argument(
        "--max-captures",
        type=int,
        default=None,
        help="Batas jumlah siklus pengambilan gambar sebelum berhenti otomatis (opsional).",
    )
    parser.add_argument(
        "--camera-index",
        type=int,
        default=None,
        help="Indeks perangkat webcam (override CAMERA_INDEX, default: 0).",
    )
    parser.add_argument(
        "--camera-backend",
        choices=["auto", "msmf", "dshow", "default"],
        default=None,
        help="Backend OpenCV untuk kamera (override CAMERA_BACKEND, default: auto).",
    )
    parser.add_argument(
        "--no-upload",
        action="store_true",
        help="Hanya simpan gambar secara lokal tanpa mengunggah ke Google Drive.",
    )
    parser.add_argument(
        "--delete-local",
        action="store_true",
        help="Hapus file gambar lokal setelah berhasil diunggah ke Google Drive.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path kustom ke file .env (opsional).",
    )
    return parser.parse_args()


def apply_cli_overrides(config: AppConfig, args: argparse.Namespace) -> AppConfig:
    if args.interval is not None:
        config.capture_interval_seconds = args.interval
    if args.camera_index is not None:
        config.camera_index = args.camera_index
    if args.camera_backend is not None:
        config.camera_backend = args.camera_backend
    if args.delete_local:
        config.delete_local_after_upload = True

    config.validate()
    if args.max_captures is not None and args.max_captures <= 0:
        raise ValueError("--max-captures harus lebih besar dari 0.")
    return config


def run_cycle(
    cycle_number: int,
    capturer: WebcamCapturer,
    uploader: Optional[GoogleDriveUploader],
    delete_local_after_upload: bool,
    logger: logging.Logger,
) -> bool:
    logger.info("--- Memulai siklus #%d ---", cycle_number)

    try:
        image_path = capturer.capture()
    except CameraError as exc:
        logger.error("Gagal mengambil gambar dari webcam: %s", exc)
        return False
    except Exception as exc:
        logger.exception("Error tidak terduga saat mengakses webcam: %s", exc)
        return False

    if uploader is None:
        logger.info("Mode --no-upload aktif. Gambar disimpan lokal di '%s'.", image_path)
        return True

    try:
        result = uploader.upload_image(image_path)
        logger.info(
            "Berhasil diunggah ke Google Drive: %s (ID: %s)",
            result["name"],
            result["id"],
        )
        if result.get("webViewLink"):
            logger.info("Tautan Google Drive: %s", result["webViewLink"])

        if delete_local_after_upload:
            try:
                image_path.unlink()
                logger.info("File lokal '%s' dihapus setelah unggah berhasil.", image_path.name)
            except OSError as exc:
                logger.warning("Gagal menghapus file lokal '%s': %s", image_path.name, exc)
        return True

    except DriveNetworkError as exc:
        logger.error("Gagal unggah (masalah jaringan): %s", exc)
        logger.warning(
            "File lokal tetap dipertahankan di '%s' agar data tidak hilang.", image_path
        )
        return False
    except DriveAuthError as exc:
        logger.error("Gagal unggah (masalah autentikasi/izin): %s", exc)
        logger.warning("File lokal tetap dipertahankan di '%s'.", image_path)
        return False
    except DriveUploadError as exc:
        logger.error("Gagal unggah (error Google Drive API): %s", exc)
        logger.warning("File lokal tetap dipertahankan di '%s'.", image_path)
        return False
    except Exception as exc:
        logger.exception("Error tidak terduga saat mengunggah ke Google Drive: %s", exc)
        return False


def main() -> int:
    args = parse_args()

    try:
        config = load_config(env_path=args.env_file)
        config = apply_cli_overrides(config, args)
    except ValueError as exc:
        print(f"[ERROR] Konfigurasi tidak valid: {exc}", file=sys.stderr)
        return 1

    logger = setup_logging(level_name=config.log_level, log_file=config.log_file)

    stop_event = threading.Event()

    def handle_shutdown_signal(signum: int, _frame: object) -> None:
        logger.info("Menerima sinyal berhenti (%s). Menghentikan program dengan rapi...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, handle_shutdown_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_shutdown_signal)

    target_folder_label = (
        config.drive_folder_id if config.drive_folder_id else "Root (My Drive)"
    )
    logger.info("Aplikasi IoT Webcam -> Google Drive dimulai.")
    logger.info(
        "Konfigurasi | Kamera: %d (%s) | Interval: %d detik | Folder lokal: %s | Tujuan Drive: %s | Upload: %s",
        config.camera_index,
        config.camera_backend,
        config.capture_interval_seconds,
        config.capture_dir,
        target_folder_label,
        "NONAKTIF (--no-upload)" if args.no_upload else "AKTIF",
    )

    capturer = WebcamCapturer(
        camera_index=config.camera_index,
        camera_backend=config.camera_backend,
        output_dir=config.capture_dir,
        image_prefix=config.image_prefix,
        image_quality=config.image_quality,
        warmup_frames=config.camera_warmup_frames,
        dark_frame_threshold=config.dark_frame_threshold,
    )

    uploader: Optional[GoogleDriveUploader] = None
    if not args.no_upload:
        uploader = GoogleDriveUploader(
            credentials_path=config.credentials_path,
            token_path=config.token_path,
            folder_id=config.drive_folder_id,
        )
        try:
            uploader.authenticate()
        except DriveAuthError as exc:
            logger.error("Inisialisasi autentikasi Google Drive gagal: %s", exc)
            return 1
        except DriveNetworkError as exc:
            logger.warning(
                "Koneksi internet tidak tersedia saat startup (%s). "
                "Program tetap berjalan dan akan mencoba autentikasi ulang pada siklus berikutnya.",
                exc,
            )

    max_cycles = 1 if args.once else args.max_captures
    cycle = 0
    last_success = True

    # Loop utama berjalan sampai menerima Ctrl+C atau batas siklus tercapai
    while not stop_event.is_set():
        cycle += 1
        last_success = run_cycle(
            cycle_number=cycle,
            capturer=capturer,
            uploader=uploader,
            delete_local_after_upload=config.delete_local_after_upload,
            logger=logger,
        )

        if max_cycles is not None and cycle >= max_cycles:
            logger.info("Batas siklus tercapai (%d/%d). Program selesai.", cycle, max_cycles)
            break

        next_run = datetime.now() + timedelta(seconds=config.capture_interval_seconds)
        logger.info(
            "Menunggu %d detik hingga pengambilan berikutnya pada %s (tekan Ctrl+C untuk berhenti).",
            config.capture_interval_seconds,
            next_run.strftime("%H:%M:%S"),
        )
        if stop_event.wait(timeout=config.capture_interval_seconds):
            break

    logger.info("Program dihentikan.")
    if args.once and not last_success:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
