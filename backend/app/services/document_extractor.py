from __future__ import annotations

import csv
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from app.integrations.google_drive.file_types import resolve_kind
from app.services.pdf_extractor import PageText, extract_pdf_pages_with_fallback


class DocumentExtractError(Exception):
    pass


def extract_document_pages(
    path: str | Path,
    *,
    mime_type: str | None = None,
    file_name: str | None = None,
) -> list[PageText]:
    path = Path(path)
    kind = resolve_kind(mime_type, file_name or path.name, path)

    if kind == "pdf":
        pages = extract_pdf_pages_with_fallback(path)
    elif kind == "html":
        pages = _extract_html(path)
    elif kind in {"text", "json", "xml", "rtf"}:
        pages = _extract_plainish(path, kind=kind)
    elif kind == "csv":
        pages = _extract_csv(path)
    elif kind == "docx":
        pages = _extract_docx(path)
    elif kind == "xlsx":
        pages = _extract_xlsx(path)
    elif kind == "pptx":
        pages = _extract_pptx(path)
    elif kind == "unsupported_hwp":
        raise DocumentExtractError(
            "한글(HWP/HWPX)은 아직 직접 읽지 못합니다. PDF로 저장해 같은 폴더에 넣어 주세요."
        )
    elif kind == "unsupported_legacy":
        raise DocumentExtractError(
            "구형 Office(DOC/XLS/PPT)는 지원하지 않습니다. DOCX/XLSX/PPTX 또는 PDF로 변환해 주세요."
        )
    else:
        raise DocumentExtractError(
            f"지원하지 않는 파일 형식입니다: mime={mime_type} name={file_name or path.name}"
        )

    pages = [p for p in pages if (p.text or "").strip()]
    if not pages:
        raise DocumentExtractError("파일에서 추출된 텍스트가 없습니다.")
    return pages


def _extract_html(path: Path) -> list[PageText]:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    text = _html_to_text(raw)
    return [PageText(page_number=1, text=_normalize_text(text))] if text.strip() else []


def _extract_plainish(path: Path, *, kind: str) -> list[PageText]:
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="ignore")
    if kind == "rtf":
        text = _rtf_to_text(text)
    elif kind == "json":
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        except json.JSONDecodeError:
            pass
    return [PageText(page_number=1, text=_normalize_text(text))] if text.strip() else []


def _extract_csv(path: Path) -> list[PageText]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    rows: list[str] = []
    reader = csv.reader(text.splitlines())
    for row in reader:
        line = " | ".join(cell.strip() for cell in row if cell is not None)
        if line.strip():
            rows.append(line)
    joined = "\n".join(rows)
    return [PageText(page_number=1, text=_normalize_text(joined))] if joined.strip() else []


def _extract_docx(path: Path) -> list[PageText]:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover
        raise DocumentExtractError("python-docx 패키지가 필요합니다.") from exc

    doc = Document(str(path))
    parts: list[str] = []
    for para in doc.paragraphs:
        t = (para.text or "").strip()
        if t:
            parts.append(t)
    for table in doc.tables:
        for row in table.rows:
            cells = [(c.text or "").strip() for c in row.cells]
            line = " | ".join(c for c in cells if c)
            if line:
                parts.append(line)
    text = "\n".join(parts)
    return [PageText(page_number=1, text=_normalize_text(text))] if text.strip() else []


def _extract_xlsx(path: Path) -> list[PageText]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise DocumentExtractError("openpyxl 패키지가 필요합니다.") from exc

    wb = load_workbook(str(path), data_only=True, read_only=True)
    pages: list[PageText] = []
    try:
        for index, sheet in enumerate(wb.worksheets, start=1):
            lines: list[str] = [f"[시트] {sheet.title}"]
            for row in sheet.iter_rows(values_only=True):
                cells = ["" if v is None else str(v).strip() for v in row]
                if any(cells):
                    lines.append(" | ".join(cells))
            text = _normalize_text("\n".join(lines))
            if text:
                pages.append(PageText(page_number=index, text=text))
    finally:
        wb.close()
    return pages


def _extract_pptx(path: Path) -> list[PageText]:
    try:
        from pptx import Presentation
    except ImportError as exc:  # pragma: no cover
        raise DocumentExtractError("python-pptx 패키지가 필요합니다.") from exc

    prs = Presentation(str(path))
    pages: list[PageText] = []
    for index, slide in enumerate(prs.slides, start=1):
        parts: list[str] = []
        for shape in slide.shapes:
            if hasattr(shape, "text"):
                t = (shape.text or "").strip()
                if t:
                    parts.append(t)
        text = _normalize_text("\n".join(parts))
        if text:
            pages.append(PageText(page_number=index, text=text))
    return pages


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self._skip = True
        if tag in {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"}:
            self._skip = False
        if tag in {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._chunks.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        text = data.strip()
        if text:
            self._chunks.append(text)

    def text(self) -> str:
        return " ".join(self._chunks)


def _html_to_text(raw: str) -> str:
    parser = _HTMLTextExtractor()
    try:
        parser.feed(raw)
        parser.close()
    except Exception:  # noqa: BLE001
        return re.sub(r"<[^>]+>", " ", raw)
    return parser.text()


def _rtf_to_text(raw: str) -> str:
    # 가벼운 RTF 태그 제거 (완벽한 파서는 아님)
    text = re.sub(r"\\'[0-9a-fA-F]{2}", " ", raw)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", " ", text)
    text = text.replace("{", " ").replace("}", " ")
    return text


def _normalize_text(text: str) -> str:
    lines = [line.strip() for line in text.replace("\x00", "").splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines).strip()
