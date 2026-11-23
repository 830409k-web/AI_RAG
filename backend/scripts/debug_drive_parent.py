from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import settings
from app.integrations.google_drive.google_drive_client import build_drive_service


def main() -> None:
    service = build_drive_service()
    root_id = settings.google_drive_root_folder_id
    meta = (
        service.files()
        .get(fileId=root_id, fields="id,name,parents", supportsAllDrives=True)
        .execute()
    )
    parents = meta.get("parents") or []
    if not parents:
        print("상위 폴더 없음 (내 드라이브 루트일 수 있음)")
        return

    parent_id = parents[0]
    print("parent_id:", parent_id)
    result = (
        service.files()
        .list(
            q=f"'{parent_id}' in parents and trashed = false",
            fields="files(id,name,mimeType)",
            pageSize=100,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    for item in result.get("files", []):
        print("-", item.get("name"), "|", item.get("mimeType"), "|", item.get("id"))


if __name__ == "__main__":
    main()
