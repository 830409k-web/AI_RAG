from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import settings
from app.integrations.google_drive.file_types import is_folder
from app.integrations.google_drive.google_drive_client import build_drive_service


def list_children(service, folder_id: str) -> list[dict]:
    items: list[dict] = []
    page_token = None
    while True:
        response = (
            service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed = false",
                fields="nextPageToken, files(id,name,mimeType)",
                pageSize=200,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        items.extend(response.get("files", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return items


def walk(service, folder_id: str, prefix: str = "") -> None:
    for item in list_children(service, folder_id):
        name = item.get("name", "")
        mime = item.get("mimeType", "")
        path = f"{prefix}/{name}" if prefix else name
        print(f"{path} | {mime} | {item.get('id')}")
        if is_folder(mime):
            walk(service, item["id"], path)


def main() -> None:
    service = build_drive_service()
    root_id = settings.google_drive_root_folder_id
    meta = service.files().get(fileId=root_id, fields="id,name", supportsAllDrives=True).execute()
    print("ROOT:", meta.get("name"), meta.get("id"))
    walk(service, root_id)


if __name__ == "__main__":
    main()
