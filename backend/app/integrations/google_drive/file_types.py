MIME_PDF = "application/pdf"
MIME_GOOGLE_FOLDER = "application/vnd.google-apps.folder"


def is_pdf(mime_type: str | None) -> bool:
    return mime_type == MIME_PDF


def is_folder(mime_type: str | None) -> bool:
    return mime_type == MIME_GOOGLE_FOLDER


def is_download_target(mime_type: str | None) -> bool:
    """현재 Phase에서 실제 다운로드 대상 MIME."""
    return is_pdf(mime_type)
