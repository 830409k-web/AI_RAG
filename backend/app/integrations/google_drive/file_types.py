from __future__ import annotations

from pathlib import Path

# --- MIME ---
MIME_PDF = "application/pdf"
MIME_GOOGLE_FOLDER = "application/vnd.google-apps.folder"

MIME_HTML = "text/html"
MIME_PLAIN = "text/plain"
MIME_CSV = "text/csv"
MIME_MARKDOWN = "text/markdown"
MIME_XML = "application/xml"
MIME_JSON = "application/json"
MIME_RTF = "application/rtf"

MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIME_XLSM = "application/vnd.ms-excel.sheet.macroEnabled.12"
MIME_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

MIME_MS_DOC = "application/msword"
MIME_MS_XLS = "application/vnd.ms-excel"
MIME_MS_PPT = "application/vnd.ms-powerpoint"

MIME_HWP = "application/x-hwp"
MIME_HWPX = "application/hwp+zip"
MIME_HWP_ALT = "application/haansofthwp"

MIME_GDOC = "application/vnd.google-apps.document"
MIME_GSHEET = "application/vnd.google-apps.spreadsheet"
MIME_GSLIDE = "application/vnd.google-apps.presentation"
MIME_GDRAW = "application/vnd.google-apps.drawing"

# 구글 문서는 export 해서 받음
GOOGLE_EXPORT: dict[str, tuple[str, str]] = {
    MIME_GDOC: (MIME_DOCX, ".docx"),
    MIME_GSHEET: (MIME_XLSX, ".xlsx"),
    MIME_GSLIDE: (MIME_PDF, ".pdf"),
    MIME_GDRAW: (MIME_PDF, ".pdf"),
}

# 직접 다운로드 가능한 문서
DIRECT_DOWNLOAD_MIMES: set[str] = {
    MIME_PDF,
    MIME_HTML,
    "application/xhtml+xml",
    MIME_PLAIN,
    MIME_CSV,
    MIME_MARKDOWN,
    MIME_XML,
    "text/xml",
    MIME_JSON,
    MIME_RTF,
    "text/rtf",
    MIME_DOCX,
    MIME_XLSX,
    MIME_XLSM,
    MIME_PPTX,
}

# 확장자로도 판별 (Drive MIME이 애매할 때)
EXTENSION_KIND: dict[str, str] = {
    ".pdf": "pdf",
    ".html": "html",
    ".htm": "html",
    ".txt": "text",
    ".md": "text",
    ".markdown": "text",
    ".csv": "csv",
    ".json": "json",
    ".xml": "xml",
    ".rtf": "rtf",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".xlsm": "xlsx",
    ".pptx": "pptx",
    ".doc": "unsupported_legacy",
    ".xls": "unsupported_legacy",
    ".ppt": "unsupported_legacy",
    ".hwp": "unsupported_hwp",
    ".hwpx": "unsupported_hwp",
}

MIME_KIND: dict[str, str] = {
    MIME_PDF: "pdf",
    MIME_HTML: "html",
    "application/xhtml+xml": "html",
    MIME_PLAIN: "text",
    MIME_MARKDOWN: "text",
    MIME_CSV: "csv",
    MIME_JSON: "json",
    MIME_XML: "xml",
    "text/xml": "xml",
    MIME_RTF: "rtf",
    "text/rtf": "rtf",
    MIME_DOCX: "docx",
    MIME_XLSX: "xlsx",
    MIME_XLSM: "xlsx",
    MIME_PPTX: "pptx",
    MIME_GDOC: "gdoc",
    MIME_GSHEET: "gsheet",
    MIME_GSLIDE: "gslide",
    MIME_GDRAW: "gdraw",
    MIME_MS_DOC: "unsupported_legacy",
    MIME_MS_XLS: "unsupported_legacy",
    MIME_MS_PPT: "unsupported_legacy",
    MIME_HWP: "unsupported_hwp",
    MIME_HWPX: "unsupported_hwp",
    MIME_HWP_ALT: "unsupported_hwp",
}


def is_folder(mime_type: str | None) -> bool:
    return mime_type == MIME_GOOGLE_FOLDER


def is_pdf(mime_type: str | None) -> bool:
    return mime_type == MIME_PDF


def is_google_workspace(mime_type: str | None) -> bool:
    return bool(mime_type) and mime_type in GOOGLE_EXPORT


def is_download_target(mime_type: str | None, file_name: str | None = None) -> bool:
    """동기화·처리 대상인지."""
    if not mime_type and not file_name:
        return False
    if is_google_workspace(mime_type):
        return True
    if mime_type in DIRECT_DOWNLOAD_MIMES:
        return True
    kind = resolve_kind(mime_type, file_name)
    return kind in {
        "pdf",
        "html",
        "text",
        "csv",
        "json",
        "xml",
        "rtf",
        "docx",
        "xlsx",
        "pptx",
        "gdoc",
        "gsheet",
        "gslide",
        "gdraw",
    }


def resolve_kind(
    mime_type: str | None = None,
    file_name: str | None = None,
    path: str | Path | None = None,
) -> str:
    if mime_type and mime_type in MIME_KIND:
        return MIME_KIND[mime_type]
    name = file_name or (Path(path).name if path else "")
    ext = Path(name).suffix.lower()
    if ext in EXTENSION_KIND:
        return EXTENSION_KIND[ext]
    if mime_type and mime_type.startswith("text/"):
        return "text"
    return "unknown"


def export_spec(mime_type: str) -> tuple[str, str] | None:
    return GOOGLE_EXPORT.get(mime_type)


def human_supported_formats() -> list[str]:
    return [
        "PDF",
        "HTML/HTM",
        "TXT/MD/CSV/JSON/XML/RTF",
        "Word(DOCX)",
        "Excel(XLSX/XLSM)",
        "PowerPoint(PPTX)",
        "Google 문서/스프레드시트/슬라이드/드로잉",
    ]


def human_unsupported_formats() -> list[str]:
    return [
        "구형 Office(DOC/XLS/PPT) — DOCX/XLSX/PPTX 또는 PDF로 변환 권장",
        "한글(HWP/HWPX) — PDF로 저장 후 업로드 권장",
    ]
