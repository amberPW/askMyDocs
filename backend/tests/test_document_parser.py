from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document as DocxDocument

from app.services.document_parser import (
    DocumentParseError,
    infer_mime_type,
    normalize_text,
    parse_document,
    safe_filename,
    title_from_filename,
)


def test_safe_filename_strips_client_paths_and_control_characters() -> None:
    assert safe_filename(r"C:\Users\me\Documents\员工手册.pdf") == "员工手册.pdf"
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("bad\x00name\n.txt") == "badname.txt"
    assert safe_filename("") == "未命名文档"
    assert safe_filename(".pdf") == "pdf"


def test_infer_mime_and_title() -> None:
    assert infer_mime_type("policy.PDF") == "application/pdf"
    assert infer_mime_type("notes.md") == "text/markdown"
    assert title_from_filename("employee_handbook_2026.md") == "employee handbook 2026"


def test_normalize_text_collapses_noise() -> None:
    assert normalize_text("  第一行  \r\n\r\n\r\n第二行\t内容\x00 ") == "第一行\n\n第二行 内容"


def test_parse_markdown_with_frontmatter_and_sections(tmp_path: Path) -> None:
    content = (
        "---\n"
        "title: 员工手册\n"
        "---\n\n"
        "# 总览\n"
        "这是公司员工手册的简介。\n\n"
        "## 假期政策\n"
        "员工每年享有 10 天带薪年假。\n\n"
        "```python\n"
        "# 这不是标题\n"
        "print('hello')\n"
        "```\n\n"
        "## 申请流程\n"
        "请提前三天在系统中提交申请。\n"
    )
    path = tmp_path / "handbook.md"
    path.write_text(content, encoding="utf-8")
    parsed = parse_document(path, "handbook.md")
    assert parsed.title == "员工手册"
    assert parsed.blocks
    by_section: dict[str | None, list[str]] = {}
    for block in parsed.blocks:
        by_section.setdefault(block.section, []).append(block.text)
    assert "总览" in by_section
    assert "总览 > 假期政策" in by_section
    assert "总览 > 申请流程" in by_section
    assert any("# 这不是标题" in text for text in by_section["总览 > 假期政策"])
    assert "10 天带薪年假" in " ".join(by_section["总览 > 假期政策"])


def test_parse_markdown_uses_filename_without_frontmatter(tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_text("# 标题\n\n正文第一段。\n\n正文第二段。", encoding="utf-8")
    parsed = parse_document(path, "notes.md")
    assert parsed.title == "notes"
    assert [block.section for block in parsed.blocks] == ["标题", "标题"]


def test_parse_plain_text_split_into_paragraphs(tmp_path: Path) -> None:
    path = tmp_path / "faq.txt"
    path.write_text("第一段内容。\n\n第二段内容。\n\n\n第三段内容。", encoding="utf-8")
    parsed = parse_document(path, "faq.txt")
    assert parsed.title == "faq"
    assert [block.text for block in parsed.blocks] == [
        "第一段内容。",
        "第二段内容。",
        "第三段内容。",
    ]
    assert all(block.section is None for block in parsed.blocks)


def test_parse_html_strips_scripts_and_keeps_structure(tmp_path: Path) -> None:
    html = """
    <html><head><title>退款政策</title><style>.x{display:none}</style></head>
    <body>
      <nav>导航内容不应出现</nav>
      <main>
        <h1>退款政策</h1>
        <p>订单签收后 7 天内可以申请退货。</p>
        <script>alert('bad')</script>
        <h2>例外情况</h2>
        <ul><li>定制商品不支持无理由退货。</li><li>已拆封的贴身用品不支持退货。</li></ul>
        <table><tr><th>项目</th><th>期限</th></tr><tr><td>退货</td><td>7 天</td></tr></table>
      </main>
    </body></html>
    """
    path = tmp_path / "refund.html"
    path.write_text(html, encoding="utf-8")
    parsed = parse_document(path, "refund.html")
    assert parsed.title == "退款政策"
    joined = "\n".join(block.text for block in parsed.blocks)
    assert "7 天内可以申请退货" in joined
    assert "alert" not in joined
    assert "display:none" not in joined
    assert "导航内容不应出现" not in joined
    assert "项目 | 期限" in joined
    assert any(block.section == "退款政策 > 例外情况" for block in parsed.blocks)


def test_parse_docx_headings_paragraphs_and_tables(tmp_path: Path) -> None:
    document = DocxDocument()
    document.core_properties.title = "考勤与假期制度"
    document.add_heading("年假", level=1)
    document.add_paragraph("员工每年享有 10 天带薪年假。")
    document.add_heading("申请方式", level=2)
    document.add_paragraph("提前三天在 OA 系统提交申请。")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "假期类型"
    table.cell(0, 1).text = "天数"
    table.cell(1, 0).text = "年假"
    table.cell(1, 1).text = "10 天"
    path = tmp_path / "制度.docx"
    document.save(path)

    parsed = parse_document(path, "制度.docx")
    assert parsed.title == "考勤与假期制度"
    joined = "\n".join(block.text for block in parsed.blocks)
    assert "10 天带薪年假" in joined
    assert "假期类型 | 天数" in joined
    assert any(block.section == "年假" for block in parsed.blocks)
    assert any(block.section == "年假 > 申请方式" for block in parsed.blocks)


def _build_minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length "
        + str(len(stream)).encode("ascii")
        + b" >>\nstream\n"
        + stream
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    )
    output.extend(trailer.encode("ascii"))
    return bytes(output)


def test_parse_pdf_extracts_page_text_and_page_number(tmp_path: Path) -> None:
    path = tmp_path / "handbook.pdf"
    path.write_bytes(_build_minimal_pdf("Hello PDF knowledge base"))
    parsed = parse_document(path, "handbook.pdf")
    assert parsed.title == "handbook"
    assert parsed.page_count == 1
    assert len(parsed.blocks) == 1
    assert parsed.blocks[0].page == 1
    assert "Hello PDF knowledge base" in parsed.blocks[0].text


def test_corrupt_and_empty_files_raise_readable_errors(tmp_path: Path) -> None:
    broken_pdf = tmp_path / "broken.pdf"
    broken_pdf.write_bytes(b"not a pdf")
    with pytest.raises(DocumentParseError, match="PDF"):
        parse_document(broken_pdf, "broken.pdf")

    empty = tmp_path / "empty.txt"
    empty.write_bytes(b"")
    with pytest.raises(DocumentParseError, match="空"):
        parse_document(empty, "empty.txt")

    unsupported = tmp_path / "script.exe"
    unsupported.write_bytes(b"MZ")
    with pytest.raises(DocumentParseError, match="不支持"):
        parse_document(unsupported, "script.exe")
