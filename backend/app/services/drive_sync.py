from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.db.models.document import Document, DocumentSourceType, DocumentStatus
from app.integrations.google_drive.google_drive_service import (
    GoogleDriveService,
    parse_drive_modified_time,
)


@dataclass
class DriveSyncResult:
    discovered: int
    inserted: int
    updated: int
    unchanged: int
    errors: int
    error_details: list[str]

    def to_dict(self) -> dict:
        return {
            "discovered": self.discovered,
            "inserted": self.inserted,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "errors": self.errors,
            "error_details": self.error_details,
        }


def sync_drive_documents(db: Session, *, interactive: bool = False) -> DriveSyncResult:
    drive = GoogleDriveService(interactive=interactive)
    supported, _ = drive.scan_from_root()

    inserted = 0
    updated = 0
    unchanged = 0
    errors = 0
    error_details: list[str] = []

    source_type = DocumentSourceType.GOOGLE_DRIVE.value

    for item in supported:
        try:
            modified_at = parse_drive_modified_time(item.modified_time)
            existing = (
                db.query(Document)
                .filter(
                    Document.source_type == source_type,
                    Document.source_file_id == item.file_id,
                )
                .one_or_none()
            )

            if existing is None:
                doc = Document(
                    source_type=source_type,
                    source_file_id=item.file_id,
                    title=item.file_name,
                    mime_type=item.mime_type,
                    source_url=item.web_view_link,
                    modified_at=modified_at,
                    content_hash=None,
                    status=DocumentStatus.ACTIVE.value,
                    drive_category=item.category or None,
                    drive_relative_path=item.relative_path,
                )
                db.add(doc)
                inserted += 1
                continue

            changed = False
            if existing.title != item.file_name:
                existing.title = item.file_name
                changed = True
            if existing.mime_type != item.mime_type:
                existing.mime_type = item.mime_type
                changed = True
            if existing.source_url != item.web_view_link:
                existing.source_url = item.web_view_link
                changed = True
            if existing.modified_at != modified_at:
                existing.modified_at = modified_at
                # 파일 내용이 바뀌었을 수 있으므로 다음 process에서 다시 추출/임베딩
                existing.content_hash = None
                changed = True
            if existing.drive_category != (item.category or None):
                existing.drive_category = item.category or None
                changed = True
            if existing.drive_relative_path != item.relative_path:
                existing.drive_relative_path = item.relative_path
                changed = True

            if changed:
                updated += 1
            else:
                unchanged += 1
        except Exception as exc:
            errors += 1
            error_details.append(f"{item.file_id}: {exc}")

    db.commit()
    return DriveSyncResult(
        discovered=len(supported),
        inserted=inserted,
        updated=updated,
        unchanged=unchanged,
        errors=errors,
        error_details=error_details,
    )
