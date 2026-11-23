from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from app.integrations.google_drive.google_drive_auth import get_valid_credentials


def build_drive_service(*, interactive: bool = False):
    creds = get_valid_credentials(interactive=interactive)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def download_file_content(service, file_id: str, destination_path: str) -> None:
    from pathlib import Path

    path = Path(destination_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    request = service.files().get_media(fileId=file_id)
    with path.open("wb") as fh:
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()


def export_file_content(
    service,
    file_id: str,
    destination_path: str,
    *,
    export_mime: str,
) -> None:
    """Google Docs/Sheets/Slides 등을 다른 형식으로보내기."""
    from pathlib import Path

    path = Path(destination_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    request = service.files().export_media(fileId=file_id, mimeType=export_mime)
    with path.open("wb") as fh:
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
