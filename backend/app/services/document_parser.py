"""Convert supported upload formats into section-aware text blocks."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from bs4 import BeautifulSoup, Tag
from charset_normalizer import from_bytes
from docx import Document as DocxDocument
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph
from pypdf import PdfReader


class DocumentParseError(ValueError):
    """A user-presentable parsing failure (corrupt file, scanned PDF, ...)."""


@dataclass(frozen=True, slots=True)
class TextBlock:
    text: str
    page: int | None = None
    section: str | None = None


@dataclass(slots=True)
class ParsedDocument:
    title: str
    blocks: list[TextBlock]
    page_count: int | None = None


ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
    ".html": "text/html",
    ".htm": "text/html",
}

ACCEPT_ATTRIBUTE = ",".join(sorted(ALLOWED_EXTENSIONS))
ALLOWED_EXTENSIONS_LABEL = "PDF、DOCX、Markdown、TXT、HTML"


def safe_filename(filename: str | None) -> str:
    """Strip client paths and control characters from an uploaded filename."""
    name = (filename or "").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ch >= " " and ch != "\x7f").strip().strip(".")
    if not name:
        name = "未命名文档"
    if len(name) > 220:
        stem, suffix = Path(name).stem, Path(name).suffix
        name = stem[: 219 - len(suffix)] + suffix
    return name


def title_from_filename(filename: str) -> str:
    stem = PurePosixPath(filename.replace("\\", "/")).stem.strip()
    title = re.sub(r"[_]+", " ", stem).strip()
    return (title or "未命名文档")[:255]


def infer_mime_type(filename: str) -> str:
    return ALLOWED_EXTENSIONS.get(Path(filename).suffix.lower(), "application/octet-stream")


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lines = [re.sub(r"[ \t\f\v]+", " ", line).rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _clean_title(value: str | None, fallback: str) -> str:
    if value:
        title = re.sub(r"\s+", " ", value).strip().strip("\"'")
        if title and title.lower() not in {"untitled", "无标题", "未命名"}:
            return title[:255]
    return fallback[:255]


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, UnicodeError):
            continue
    match = from_bytes(data).best()
    if match is not None:
        return str(match)
    return data.decode("utf-8", errors="replace")


def _parse_markdown(data: bytes, filename: str) -> ParsedDocument:
    text = _decode_text(data).replace("\r\n", "\n").replace("\r", "\n")
    fallback_title = title_from_filename(filename)
    title = fallback_title

    front_matter = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", text, flags=re.S)
    if front_matter:
        for line in front_matter.group(1).splitlines():
            m = re.match(r"^\s*title\s*:\s*(.+?)\s*$", line, flags=re.I)
            if m:
                title = _clean_title(m.group(1).strip("\"'"), fallback_title)
                break
        text = text[front_matter.end() :]

    blocks: list[TextBlock] = []
    headings: list[tuple[int, str]] = []
    buffer: list[str] = []
    in_fence = False

    def current_section() -> str | None:
        return " > ".join(item[1] for item in headings) or None

    def flush() -> None:
        if not buffer:
            return
        joined = normalize_text("\n".join(buffer))
        buffer.clear()
        if joined:
            blocks.append(TextBlock(joined, section=current_section()))

    for line in text.splitlines():
        fence_match = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if fence_match:
            in_fence = not in_fence
            buffer.append(line)
            continue

        heading_match = None if in_fence else re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading_match:
            flush()
            level = len(heading_match.group(1))
            heading_text = normalize_text(heading_match.group(2)).replace("\n", " ")
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, heading_text[:200]))
            continue

        if not in_fence and not line.strip():
            flush()
        else:
            buffer.append(line)
    flush()

    if not blocks:
        raise DocumentParseError("Markdown 文档中没有可提取的文本")
    return ParsedDocument(title=title, blocks=blocks)


def _parse_text(data: bytes, filename: str) -> ParsedDocument:
    text = normalize_text(_decode_text(data))
    if not text:
        raise DocumentParseError("文本文档内容为空")
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if not paragraphs:
        raise DocumentParseError("文本文档内容为空")
    return ParsedDocument(
        title=title_from_filename(filename),
        blocks=[TextBlock(text=part) for part in paragraphs],
    )


_HTML_SKIP_TAGS = ("script", "style", "noscript", "template", "svg", "canvas")
_HTML_HEADING_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_HTML_BODY_TAGS = ("p", "li", "pre", "blockquote", "tr")
_HTML_NESTED_CONTAINERS = ("p", "li", "pre", "blockquote", "tr")


def _parse_html(data: bytes, filename: str) -> ParsedDocument:
    soup = BeautifulSoup(data, "html.parser")
    for tag in soup(_HTML_SKIP_TAGS):
        tag.decompose()

    page_title = ""
    if soup.title and soup.title.string:
        page_title = soup.title.string
    first_h1 = soup.find("h1")
    title = _clean_title(page_title, title_from_filename(filename))
    if not page_title and first_h1:
        title = _clean_title(first_h1.get_text(" ", strip=True), title)

    container: Tag = soup.find("article") or soup.find("main") or soup.body or soup
    headings: list[tuple[int, str]] = []
    blocks: list[TextBlock] = []

    def current_section() -> str | None:
        return " > ".join(item[1] for item in headings) or None

    for element in container.find_all([*_HTML_HEADING_TAGS, *_HTML_BODY_TAGS]):
        if element.find_parent(_HTML_NESTED_CONTAINERS) is not None:
            continue
        if element.name in _HTML_HEADING_TAGS:
            level = int(element.name[1])
            heading_text = normalize_text(element.get_text(" ", strip=True)).replace("\n", " ")
            if not heading_text:
                continue
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, heading_text[:200]))
            continue

        if element.name == "tr":
            cells = [
                normalize_text(cell.get_text(" ", strip=True))
                for cell in element.find_all(["th", "td"], recursive=False)
            ]
            text = " | ".join(cell for cell in cells if cell)
        else:
            raw = element.get_text("\n" if element.name == "pre" else " ", strip=True)
            text = normalize_text(raw)
        if text:
            blocks.append(TextBlock(text=text, section=current_section()))

    if not blocks:
        fallback = normalize_text(container.get_text("\n", strip=True))
        if fallback:
            blocks.append(TextBlock(text=fallback))
    if not blocks:
        raise DocumentParseError("HTML 文档中没有可提取的文本")
    return ParsedDocument(title=title, blocks=blocks)


def _parse_pdf(data: bytes, filename: str) -> ParsedDocument:
    if not data.lstrip().startswith(b"%PDF"):
        raise DocumentParseError("文件不是有效的 PDF")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise DocumentParseError("PDF 已加密，无法读取") from exc
        if len(reader.pages) == 0:
            raise DocumentParseError("PDF 中没有页面")

        blocks: list[TextBlock] = []
        for page_number, page in enumerate(reader.pages, start=1):
            try:
                raw = page.extract_text() or ""
            except Exception:
                raw = ""
            text = normalize_text(raw)
            if text:
                blocks.append(TextBlock(text=text, page=page_number))

        if not blocks:
            raise DocumentParseError("PDF 中没有可提取的文本（可能是扫描件，暂不支持 OCR）")

        metadata = reader.metadata
        raw_title = None
        if metadata:
            raw_title = getattr(metadata, "title", None) or (
                metadata.get("/Title") if hasattr(metadata, "get") else None
            )
        title = _clean_title(str(raw_title) if raw_title else None, title_from_filename(filename))
        return ParsedDocument(title=title, blocks=blocks, page_count=len(reader.pages))
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError("PDF 解析失败，文件可能已损坏") from exc


def _parse_docx(data: bytes, filename: str) -> ParsedDocument:
    try:
        document = DocxDocument(io.BytesIO(data))
    except Exception as exc:
        raise DocumentParseError("DOCX 解析失败，文件可能已损坏") from exc

    headings: list[tuple[int, str]] = []
    blocks: list[TextBlock] = []

    def current_section() -> str | None:
        return " > ".join(item[1] for item in headings) or None

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1] if isinstance(child.tag, str) else ""
        if tag == "p":
            paragraph = DocxParagraph(child, document)
            text = normalize_text(paragraph.text)
            style_name = paragraph.style.name if paragraph.style is not None else ""
            heading_match = re.match(r"^(?:Heading|标题)\s*(\d+)", style_name or "", flags=re.I)
            if heading_match:
                level = int(heading_match.group(1))
                if text:
                    while headings and headings[-1][0] >= level:
                        headings.pop()
                    headings.append((level, text.replace("\n", " ")[:200]))
                continue
            if text:
                blocks.append(TextBlock(text=text, section=current_section()))
        elif tag == "tbl":
            table = DocxTable(child, document)
            rows: list[str] = []
            for row in table.rows:
                cells = [normalize_text(cell.text).replace("\n", " ") for cell in row.cells]
                if any(cells):
                    rows.append(" | ".join(cells))
            if rows:
                blocks.append(TextBlock(text="\n".join(rows), section=current_section()))

    if not blocks:
        raise DocumentParseError("DOCX 文档中没有可提取的文本")

    core_title = ""
    try:
        core_title = document.core_properties.title or ""
    except Exception:
        pass
    return ParsedDocument(
        title=_clean_title(core_title, title_from_filename(filename)),
        blocks=blocks,
    )


def parse_document(path: Path, filename: str) -> ParsedDocument:
    """Parse a stored document. Raises DocumentParseError for user-fixable issues."""
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise DocumentParseError(f"不支持的文件格式：{suffix or '未知'}")
    try:
        data = path.read_bytes()
    except FileNotFoundError as exc:
        raise DocumentParseError("原始文件不存在，请重新上传") from exc
    if not data:
        raise DocumentParseError("文件内容为空")

    if suffix == ".pdf":
        return _parse_pdf(data, filename)
    if suffix == ".docx":
        return _parse_docx(data, filename)
    if suffix in {".md", ".markdown"}:
        return _parse_markdown(data, filename)
    if suffix in {".html", ".htm"}:
        return _parse_html(data, filename)
    return _parse_text(data, filename)
