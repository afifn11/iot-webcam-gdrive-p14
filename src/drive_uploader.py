from __future__ import annotations

import json
import logging
import socket
from pathlib import Path
from typing import Any

import httplib2
from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

logger = logging.getLogger("iot_webcam_gdrive.drive")

# Pakai scope drive penuh supaya bisa upload ke folder yang dibuat manual lewat Folder ID
SCOPES = ["https://www.googleapis.com/auth/drive"]


class DriveAuthError(Exception):
    pass


class DriveNetworkError(Exception):
    pass


class DriveUploadError(Exception):
    pass


class GoogleDriveUploader:
    def __init__(
        self,
        credentials_path: Path = Path("credentials.json"),
        token_path: Path = Path("token.json"),
        folder_id: str = "",
    ) -> None:
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.folder_id = folder_id.strip()
        self._service: Any = None

    def _validate_credentials_file(self) -> None:
        if not self.credentials_path.exists():
            raise DriveAuthError(
                f"File kredensial '{self.credentials_path}' tidak ditemukan. "
                "Unduh OAuth Client ID (Desktop app) dari Google Cloud Console "
                "lalu simpan sebagai 'credentials.json' di folder proyek."
            )
        try:
            content = json.loads(self.credentials_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DriveAuthError(
                f"File kredensial '{self.credentials_path}' tidak valid atau rusak: {exc}"
            ) from exc

        if "installed" not in content and "web" not in content:
            raise DriveAuthError(
                f"Format '{self.credentials_path}' tidak sesuai OAuth Client ID Desktop App "
                "(key 'installed' tidak ditemukan)."
            )

    def _load_existing_token(self) -> Credentials | None:
        if not self.token_path.exists():
            return None
        try:
            return Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            logger.warning(
                "File token '%s' tidak valid atau rusak (%s). Autentikasi ulang diperlukan.",
                self.token_path,
                exc,
            )
            return None

    def _save_token(self, creds: Credentials) -> None:
        try:
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            self.token_path.write_text(creds.to_json(), encoding="utf-8")
            logger.info("Token autentikasi tersimpan di '%s'.", self.token_path)
        except OSError as exc:
            logger.warning("Gagal menyimpan token ke '%s': %s", self.token_path, exc)

    def _run_oauth_flow(self) -> Credentials:
        self._validate_credentials_file()
        logger.info(
            "Membuka browser untuk login OAuth Google Drive (menggunakan '%s')...",
            self.credentials_path,
        )
        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.credentials_path), SCOPES
            )
            return flow.run_local_server(port=0)
        except (TransportError, socket.gaierror, ConnectionError, TimeoutError, OSError) as exc:
            raise DriveNetworkError(
                f"Koneksi internet bermasalah saat proses autentikasi Google Drive: {exc}"
            ) from exc
        except Exception as exc:
            raise DriveAuthError(
                f"Autentikasi OAuth Google Drive gagal atau dibatalkan: {exc}"
            ) from exc

    def authenticate(self) -> None:
        creds = self._load_existing_token()

        if creds and creds.valid:
            logger.debug("Menggunakan token Google Drive yang masih aktif.")
        elif creds and creds.expired and creds.refresh_token:
            logger.info("Token Google Drive kedaluwarsa, melakukan refresh otomatis...")
            try:
                creds.refresh(Request())
                self._save_token(creds)
            except RefreshError as exc:
                logger.warning(
                    "Refresh token ditolak/dicabut (%s). Memulai autentikasi ulang...", exc
                )
                creds = self._run_oauth_flow()
                self._save_token(creds)
            except (TransportError, socket.gaierror, ConnectionError, TimeoutError, OSError) as exc:
                raise DriveNetworkError(
                    f"Tidak dapat menyegarkan token karena koneksi internet terputus: {exc}"
                ) from exc
        else:
            creds = self._run_oauth_flow()
            self._save_token(creds)

        try:
            self._service = build("drive", "v3", credentials=creds, cache_discovery=False)
            logger.info("Koneksi ke Google Drive API berhasil diinisialisasi.")
        except (TransportError, httplib2.ServerNotFoundError, socket.gaierror, OSError) as exc:
            raise DriveNetworkError(
                f"Gagal menginisialisasi layanan Google Drive karena masalah jaringan: {exc}"
            ) from exc

    def upload_image(self, file_path: Path) -> dict[str, str]:
        if not file_path.exists():
            raise FileNotFoundError(f"File gambar '{file_path}' tidak ditemukan.")

        if self._service is None:
            self.authenticate()

        file_metadata: dict[str, Any] = {"name": file_path.name}
        if self.folder_id:
            file_metadata["parents"] = [self.folder_id]

        media = MediaFileUpload(str(file_path), mimetype="image/jpeg", resumable=True)

        try:
            uploaded = (
                self._service.files()
                .create(
                    body=file_metadata,
                    media_body=media,
                    fields="id, name, webViewLink",
                )
                .execute()
            )
            return {
                "id": uploaded.get("id", ""),
                "name": uploaded.get("name", file_path.name),
                "webViewLink": uploaded.get("webViewLink", ""),
            }
        except HttpError as exc:
            status_code = exc.resp.status if exc.resp is not None else None
            if status_code == 401:
                self._service = None
                raise DriveAuthError(
                    "Sesi autentikasi Google Drive tidak valid (HTTP 401). "
                    "Hapus 'token.json' lalu jalankan ulang program untuk login ulang."
                ) from exc
            if status_code == 403:
                raise DriveAuthError(
                    "Akses ke Google Drive ditolak (HTTP 403). Pastikan Google Drive API "
                    "sudah aktif dan akun Anda memiliki izin tulis pada folder tujuan."
                ) from exc
            if status_code == 404:
                raise DriveUploadError(
                    f"Folder tujuan Google Drive dengan ID '{self.folder_id}' tidak ditemukan "
                    "(HTTP 404). Periksa kembali GOOGLE_DRIVE_FOLDER_ID di file .env."
                ) from exc
            raise DriveUploadError(
                f"Google Drive API mengembalikan error HTTP {status_code}: {exc}"
            ) from exc
        except (
            httplib2.ServerNotFoundError,
            TransportError,
            socket.gaierror,
            ConnectionError,
            TimeoutError,
            OSError,
        ) as exc:
            raise DriveNetworkError(
                f"Koneksi internet terputus saat mengunggah '{file_path.name}': {exc}"
            ) from exc
