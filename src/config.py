from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

VALID_CAMERA_BACKENDS = {"auto", "msmf", "dshow", "default"}


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _parse_int(value: str | None, default: int, field_name: str) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        return int(value.strip())
    except ValueError as exc:
        raise ValueError(
            f"Konfigurasi {field_name} harus berupa bilangan bulat, diterima: '{value}'."
        ) from exc


def _parse_float(value: str | None, default: float, field_name: str) -> float:
    if value is None or value.strip() == "":
        return default
    try:
        return float(value.strip())
    except ValueError as exc:
        raise ValueError(
            f"Konfigurasi {field_name} harus berupa angka desimal, diterima: '{value}'."
        ) from exc


@dataclass
class AppConfig:
    camera_index: int = 0
    camera_backend: str = "auto"
    capture_interval_seconds: int = 300
    capture_dir: Path = Path("captures")
    image_prefix: str = "webcam"
    image_quality: int = 90
    camera_warmup_frames: int = 15
    dark_frame_threshold: float = 5.0
    credentials_path: Path = Path("credentials.json")
    token_path: Path = Path("token.json")
    drive_folder_id: str = ""
    delete_local_after_upload: bool = False
    log_level: str = "INFO"
    log_file: Optional[Path] = Path("logs/app.log")

    def validate(self) -> None:
        if self.camera_index < 0:
            raise ValueError("CAMERA_INDEX tidak boleh bernilai negatif.")
        if self.camera_backend not in VALID_CAMERA_BACKENDS:
            raise ValueError(
                f"CAMERA_BACKEND tidak valid: '{self.camera_backend}'. "
                f"Pilihan yang didukung: {', '.join(sorted(VALID_CAMERA_BACKENDS))}."
            )
        if self.capture_interval_seconds <= 0:
            raise ValueError("CAPTURE_INTERVAL_SECONDS harus lebih besar dari 0 detik.")
        if not (1 <= self.image_quality <= 100):
            raise ValueError("IMAGE_QUALITY harus berada di antara 1 sampai 100.")
        if self.camera_warmup_frames < 0:
            raise ValueError("CAMERA_WARMUP_FRAMES tidak boleh bernilai negatif.")
        if self.dark_frame_threshold < 0 or self.dark_frame_threshold > 255:
            raise ValueError("DARK_FRAME_THRESHOLD harus berada di antara 0 sampai 255.")
        if not self.image_prefix.strip():
            raise ValueError("IMAGE_PREFIX tidak boleh kosong.")


def load_config(env_path: Path | None = None) -> AppConfig:
    load_dotenv(dotenv_path=env_path)

    log_file_raw = os.getenv("LOG_FILE", "logs/app.log").strip()
    log_file = Path(log_file_raw) if log_file_raw else None

    config = AppConfig(
        camera_index=_parse_int(os.getenv("CAMERA_INDEX"), 0, "CAMERA_INDEX"),
        camera_backend=os.getenv("CAMERA_BACKEND", "auto").strip().lower() or "auto",
        capture_interval_seconds=_parse_int(
            os.getenv("CAPTURE_INTERVAL_SECONDS"), 300, "CAPTURE_INTERVAL_SECONDS"
        ),
        capture_dir=Path(os.getenv("CAPTURE_DIR", "captures").strip() or "captures"),
        image_prefix=os.getenv("IMAGE_PREFIX", "webcam").strip() or "webcam",
        image_quality=_parse_int(os.getenv("IMAGE_QUALITY"), 90, "IMAGE_QUALITY"),
        camera_warmup_frames=_parse_int(
            os.getenv("CAMERA_WARMUP_FRAMES"), 15, "CAMERA_WARMUP_FRAMES"
        ),
        dark_frame_threshold=_parse_float(
            os.getenv("DARK_FRAME_THRESHOLD"), 5.0, "DARK_FRAME_THRESHOLD"
        ),
        credentials_path=Path(
            os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json").strip()
            or "credentials.json"
        ),
        token_path=Path(
            os.getenv("GOOGLE_TOKEN_PATH", "token.json").strip() or "token.json"
        ),
        drive_folder_id=os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip(),
        delete_local_after_upload=_parse_bool(
            os.getenv("DELETE_LOCAL_AFTER_UPLOAD"), default=False
        ),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        log_file=log_file,
    )
    config.validate()
    return config
