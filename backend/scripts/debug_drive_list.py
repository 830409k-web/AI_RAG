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
    print("root_id:", root_id)

    meta = (
        service.files()
        .get(
            fileId=root_id,
            fields="id,name,mimeType,driveId,parents,owners,shared,capabilities",
            supportsAllDrives=True,
        )
        .execute()
    )
    print("meta:", meta)

    result = (
        service.files()
        .list(
            q=f"'{root_id}' in parents and trashed = false",
            fields="files(id,name,mimeType,shortcutDetails)",
            pageSize=100,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    files = result.get("files", [])
    print("child_count:", len(files))
    for item in files:
        print("-", item.get("name"), item.get("mimeType"), item.get("id"))


if __name__ == "__main__":
    main()
