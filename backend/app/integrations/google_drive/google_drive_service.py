from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from app.config import settings
from app.integrations.google_drive.file_types import (
    export_spec,
    is_download_target,
    is_folder,
    is_google_workspace,
    is_pdf,
)
from app.integrations.google_drive.google_drive_auth import GoogleDriveAuthError, get_auth_status
from app.integrations.google_drive.google_drive_client import (
    build_drive_service,
    download_file_content,
    export_file_content,
)

LIST_FIELDS = "nextPageToken, files(id, name, mimeType, modifiedTime, webViewLink, parents)"


@dataclass
class DriveFileItem:
    file_id: str
    file_name: str
    mime_type: str
    web_view_link: str | None
    modified_time: str | None
    parent_folder_id: str | None
    relative_path: str
    company: str
    document_type: str
    category: str
    is_pdf: bool
    is_supported: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_path_labels(path_parts: list[str]) -> tuple[str, str, str]:
    """법인 / 문서유형 / category 라벨을 만든다.

    예: ["01. 스틸", "01. 정관"]
      -> company=01. 스틸, document_type=01. 정관, category=01. 스틸/01. 정관
    """
    company = path_parts[0] if len(path_parts) >= 1 else ""
    document_type = path_parts[1] if len(path_parts) >= 2 else ""
    if company and document_type:
        category = f"{company}/{document_type}"
    else:
        category = company or document_type
    return company, document_type, category


class GoogleDriveService:
    def __init__(self, *, interactive: bool = False):
        self.interactive = interactive
        self._service = None

    @property
    def service(self):
        if self._service is None:
            self._service = build_drive_service(interactive=self.interactive)
        return self._service

    def health_check(self) -> dict:
        auth = get_auth_status()
        if not auth.get("authenticated"):
            return {
                "status": "degraded",
                "authenticated": False,
                **auth,
            }

        root_id = settings.google_drive_root_folder_id
        if not root_id:
            return {
                "status": "degraded",
                "authenticated": True,
                "root_folder_configured": False,
                "reason": "missing_root_folder_id",
                "detail": "GOOGLE_DRIVE_ROOT_FOLDER_ID 환경변수를 설정하세요.",
            }

        try:
            meta = (
                self.service.files()
                .get(fileId=root_id, fields="id, name, mimeType")
                .execute()
            )
            return {
                "status": "ok",
                "authenticated": True,
                "root_folder_configured": True,
                "root_folder_id": meta.get("id"),
                "root_folder_name": meta.get("name"),
            }
        except Exception as exc:
            return {
                "status": "error",
                "authenticated": True,
                "root_folder_configured": True,
                "reason": "drive_api_error",
                "detail": str(exc),
            }

    def _list_children(self, folder_id: str) -> list[dict]:
        items: list[dict] = []
        page_token = None
        while True:
            response = (
                self.service.files()
                .list(
                    q=f"'{folder_id}' in parents and trashed = false",
                    fields=LIST_FIELDS,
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

    def scan_from_root(self) -> tuple[list[DriveFileItem], list[DriveFileItem]]:
        """(지원 문서, 전체 파일) 반환."""
        root_id = settings.google_drive_root_folder_id
        if not root_id:
            raise GoogleDriveAuthError("GOOGLE_DRIVE_ROOT_FOLDER_ID가 설정되지 않았습니다.")

        all_files: list[DriveFileItem] = []
        supported: list[DriveFileItem] = []

        def walk(folder_id: str, path_parts: list[str]) -> None:
            for item in self._list_children(folder_id):
                mime = item.get("mimeType", "")
                name = item.get("name", "")
                parents = item.get("parents") or []
                parent_id = parents[0] if parents else None

                if is_folder(mime):
                    walk(item["id"], path_parts + [name])
                    continue

                company, document_type, category = build_path_labels(path_parts)
                relative_path = "/".join(path_parts + [name]) if path_parts else name
                ok = is_download_target(mime, name)
                record = DriveFileItem(
                    file_id=item["id"],
                    file_name=name,
                    mime_type=mime,
                    web_view_link=item.get("webViewLink"),
                    modified_time=item.get("modifiedTime"),
                    parent_folder_id=parent_id,
                    relative_path=relative_path,
                    company=company,
                    document_type=document_type,
                    category=category,
                    is_pdf=is_pdf(mime),
                    is_supported=ok,
                )
                all_files.append(record)
                if ok:
                    supported.append(record)

        walk(root_id, [])
        return supported, all_files

    def download_file(self, file_id: str, file_name: str) -> tuple[str, str]:
        """파일을 내려받고 (로컬경로, 추출용 MIME)을 반환."""
        meta = (
            self.service.files()
            .get(fileId=file_id, fields="id, name, mimeType")
            .execute()
        )
        mime = meta.get("mimeType") or ""
        name = file_name or meta.get("name") or file_id
        if not is_download_target(mime, name):
            raise ValueError(f"다운로드 대상이 아닌 MIME 타입입니다: {mime}")

        safe_name = name.replace("/", "_").replace("\\", "_")
        settings.google_drive_download_dir.mkdir(parents=True, exist_ok=True)

        if is_google_workspace(mime):
            spec = export_spec(mime)
            if not spec:
                raise ValueError(f"구글 문서 export 설정을 찾을 수 없습니다: {mime}")
            export_mime, ext = spec
            destination = settings.google_drive_download_dir / f"{file_id}_{safe_name}{ext}"
            export_file_content(
                self.service,
                file_id,
                str(destination),
                export_mime=export_mime,
            )
            return str(destination), export_mime

        destination = settings.google_drive_download_dir / f"{file_id}_{safe_name}"
        download_file_content(self.service, file_id, str(destination))
        return str(destination), mime

    def download_pdf(self, file_id: str, file_name: str) -> str:
        """하위 호환: 경로만 반환."""
        path, _ = self.download_file(file_id, file_name)
        return path


def parse_drive_modified_time(value: str | None) -> datetime | None:
    if not value:
        return None
    # Google Drive RFC3339 e.g. 2026-03-30T12:34:56.000Z
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)
