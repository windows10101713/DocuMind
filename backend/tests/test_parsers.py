from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

import app.main as main
from app.parsers import (
    DOCUMENT_EXTENSIONS,
    DocumentParseError,
    extract_document_sections,
    extract_document_text,
    validate_document_content,
)


FORMAT_SENTINEL = "FORMAT_FINAL_LINE_SENTINEL"


def _pdf_fixture(text):
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for object_number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{object_number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    output.extend(b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:]))
    output.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF".encode())
    return bytes(output)


def _format_fixture(extension):
    if extension == ".pdf":
        return _pdf_fixture(FORMAT_SENTINEL)
    if extension == ".xls":
        import xlwt

        workbook = xlwt.Workbook()
        workbook.add_sheet("Data").write(0, 0, FORMAT_SENTINEL)
        stream = BytesIO()
        workbook.save(stream)
        return stream.getvalue()
    if extension in {".docx", ".pptx", ".xlsx", ".odt", ".ods", ".odp", ".epub"}:
        if extension == ".docx":
            from docx import Document

            document = Document()
            document.add_paragraph(FORMAT_SENTINEL)
            stream = BytesIO()
            document.save(stream)
            return stream.getvalue()
        if extension == ".pptx":
            from pptx import Presentation
            from pptx.util import Inches

            presentation = Presentation()
            slide = presentation.slides.add_slide(presentation.slide_layouts[6])
            slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1)).text = FORMAT_SENTINEL
            stream = BytesIO()
            presentation.save(stream)
            return stream.getvalue()
        if extension == ".xlsx":
            from openpyxl import Workbook

            workbook = Workbook()
            workbook.active["A1"] = FORMAT_SENTINEL
            stream = BytesIO()
            workbook.save(stream)
            return stream.getvalue()
        if extension in {".odt", ".ods", ".odp"}:
            from odf.draw import Frame, Page, TextBox
            from odf.opendocument import OpenDocumentPresentation, OpenDocumentSpreadsheet, OpenDocumentText
            from odf.table import Table, TableCell, TableRow
            from odf.text import P

            if extension == ".odt":
                document = OpenDocumentText()
                document.text.addElement(P(text=FORMAT_SENTINEL))
            elif extension == ".odp":
                document = OpenDocumentPresentation()
                page = Page(name="Slide 1", masterpagename="Default")
                frame = Frame(width="10cm", height="3cm", x="1cm", y="1cm")
                text_box = TextBox()
                text_box.addElement(P(text=FORMAT_SENTINEL))
                frame.addElement(text_box)
                page.addElement(frame)
                document.presentation.addElement(page)
            else:
                document = OpenDocumentSpreadsheet()
                table = Table(name="Data")
                row = TableRow()
                cell = TableCell(valuetype="string")
                cell.addElement(P(text=FORMAT_SENTINEL))
                row.addElement(cell)
                table.addElement(row)
                document.spreadsheet.addElement(table)
            stream = BytesIO()
            document.write(stream)
            return stream.getvalue()
        stream = BytesIO()
        with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
            archive.writestr("mimetype", "application/epub+zip", compress_type=0)
            archive.writestr("META-INF/container.xml", "<container/>")
            archive.writestr("OEBPS/chapter.xhtml", f"<html><body><p>{FORMAT_SENTINEL}</p></body></html>")
        return stream.getvalue()
    if extension == ".ipynb":
        import json

        return json.dumps({"cells": [{"cell_type": "markdown", "source": [FORMAT_SENTINEL]}]}).encode()
    if extension in {".json", ".jsonl"}:
        import json

        value = {"final_line": FORMAT_SENTINEL}
        return json.dumps(value).encode() if extension == ".json" else (json.dumps(value) + "\n").encode()
    if extension in {".yaml", ".yml"}:
        return f"final_line: {FORMAT_SENTINEL}".encode()
    if extension == ".toml":
        return f'final_line = "{FORMAT_SENTINEL}"'.encode()
    if extension in {".html", ".htm"}:
        return f"<html><body><p>{FORMAT_SENTINEL}</p></body></html>".encode()
    if extension == ".xml":
        return f"<root><final>{FORMAT_SENTINEL}</final></root>".encode()
    if extension in {".csv", ".tsv"}:
        delimiter = "," if extension == ".csv" else "\t"
        return f"label{delimiter}value\nfinal{delimiter}{FORMAT_SENTINEL}".encode()
    if extension == ".rtf":
        return f"{{\\rtf1\\ansi\\par {FORMAT_SENTINEL}}}".encode()
    return f"representative text\n{FORMAT_SENTINEL}".encode()


@pytest.mark.parametrize("extension", sorted(DOCUMENT_EXTENSIONS))
def test_every_supported_extension_uploads_and_indexes_final_line(extension, monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / f"storage-{extension[1:]}")
    client, _ = test_account_factory()
    content = _format_fixture(extension)

    uploaded = client.post(
        "/api/documents",
        files={"file": (f"sample{extension}", content, "application/octet-stream")},
    )

    assert uploaded.status_code == 201, extension
    assert uploaded.json()["status"] == "ready", extension
    document = main.DOCUMENTS[uploaded.json()["id"]]
    assert FORMAT_SENTINEL in document.extracted_text, extension
    assert any(FORMAT_SENTINEL in chunk.content for chunk in document.chunks), extension


@pytest.mark.parametrize(
    ("extension", "content", "expected"),
    [
        (".txt", b"plain text sample", "plain text sample"),
        (".md", b"# Heading\n\nmarkdown body", "markdown body"),
        (".csv", b"name,score\nKim,95", "Kim | 95"),
        (".tsv", b"name\tscore\nKim\t95", "Kim | 95"),
        (".json", b'{"name":"Kim"}', '"name": "Kim"'),
        (".jsonl", b'{"name":"Kim"}\n{"score":95}', '"score": 95'),
        (".yaml", b"name: Kim\nscore: 95", "name: Kim"),
        (".toml", b'name = "Kim"', '"name": "Kim"'),
        (".xml", b"<root><name>Kim</name></root>", "Kim"),
        (".html", b"<html><body><p>visible</p><script>secret()</script></body></html>", "visible"),
        (".rtf", b"{\\rtf1\\ansi RTF sample}", "RTF sample"),
        (".py", b"def answer():\n    return 42", "return 42"),
        (".sql", b"SELECT count(*) FROM documents;", "SELECT count(*)"),
        (".properties", b"service.name=DocuMind", "service.name=DocuMind"),
        (".log", b"2026-10-30 INFO ready", "INFO ready"),
        (".bicep", b"param location string", "param location string"),
        (".astro", b"---\nconst title = 'DocuMind';\n---", "DocuMind"),
        (".dart", b"void main() { print('ready'); }", "print('ready')"),
        (".ex", b"defmodule Sample do\nend", "defmodule Sample"),
        (".gradle", b"plugins { id 'java' }", "plugins"),
        (".graphqls", b"type Query { status: String }", "type Query"),
        (".hs", b"main = putStrLn \"ready\"", "putStrLn"),
        (".lua", b"print('ready')", "print('ready')"),
        (".nix", b"{ packages = [ ]; }", "packages"),
        (".r", b"summary(c(1, 2, 3))", "summary"),
        (".sol", b"contract Sample {}", "contract Sample"),
        (".tfvars", b"location = \"koreacentral\"", "koreacentral"),
        (".zig", b"pub fn main() void {}", "pub fn main"),
    ],
)
def test_text_document_formats_extract(extension, content, expected):
    validate_document_content(extension, content)
    extracted = extract_document_text(extension, content)
    assert expected in extracted
    if extension == ".html":
        assert "secret()" not in extracted


def test_docx_extracts_paragraph_and_table():
    from docx import Document

    document = Document()
    document.add_paragraph("DOCX paragraph")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "First"
    table.cell(0, 1).text = "Second"
    stream = BytesIO()
    document.save(stream)
    content = stream.getvalue()

    validate_document_content(".docx", content)
    extracted = extract_document_text(".docx", content)
    assert "DOCX paragraph" in extracted
    assert "First | Second" in extracted


def test_pptx_preserves_slide_location():
    from pptx import Presentation
    from pptx.util import Inches

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    shape = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    shape.text = "PPTX slide text"
    stream = BytesIO()
    presentation.save(stream)

    sections = __import__("app.parsers", fromlist=["extract_document_sections"]).extract_document_sections(".pptx", stream.getvalue())
    assert sections[0].location == "slide 1"
    assert "PPTX slide text" in sections[0].text


def test_xlsx_and_xls_extract_sheet_locations():
    from openpyxl import Workbook
    import xlwt
    from app.parsers import extract_document_sections

    workbook = Workbook()
    workbook.active["A1"] = "XLSX value"
    stream = BytesIO()
    workbook.save(stream)
    sections = extract_document_sections(".xlsx", stream.getvalue())
    assert sections[0].location == "sheet Sheet"
    assert "XLSX value" in sections[0].text

    legacy = xlwt.Workbook()
    sheet = legacy.add_sheet("Data")
    sheet.write(0, 0, "XLS value")
    stream = BytesIO()
    legacy.save(stream)
    sections = extract_document_sections(".xls", stream.getvalue())
    assert sections[0].location == "sheet Data"
    assert "XLS value" in sections[0].text


def test_epub_extracts_chapter_html():
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=0)
        archive.writestr("META-INF/container.xml", "<container/>")
        archive.writestr("OEBPS/chapter.xhtml", "<html><body><p>EPUB chapter text</p></body></html>")

    validate_document_content(".epub", stream.getvalue())
    assert "EPUB chapter text" in extract_document_text(".epub", stream.getvalue())


def test_ipynb_extracts_cell_sources_without_outputs():
    import json

    content = json.dumps({
        "cells": [
            {"cell_type": "markdown", "source": ["# Analysis\n", "Notebook text"]},
            {"cell_type": "code", "source": ["print('safe')"], "outputs": [{"text": ["secret output"]}]},
        ],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 5,
    }).encode("utf-8")

    sections = __import__("app.parsers", fromlist=["extract_document_sections"]).extract_document_sections(".ipynb", content)
    assert sections[0].location == "cell 1 (markdown)"
    assert "Notebook text" in sections[0].text
    assert "print('safe')" in sections[1].text
    assert "secret output" not in extract_document_text(".ipynb", content)


def test_ipynb_rejects_invalid_json():
    with pytest.raises(DocumentParseError) as error:
        validate_document_content(".ipynb", b"{not json}")
    assert error.value.code == "INVALID_NOTEBOOK"


def test_odf_text_and_spreadsheet_extract():
    from odf.opendocument import OpenDocumentSpreadsheet, OpenDocumentText
    from odf.table import Table, TableCell, TableRow
    from odf.text import P
    from app.parsers import extract_document_sections

    text_document = OpenDocumentText()
    text_document.text.addElement(P(text="ODT paragraph text"))
    stream = BytesIO()
    text_document.write(stream)
    validate_document_content(".odt", stream.getvalue())
    assert "ODT paragraph text" in extract_document_text(".odt", stream.getvalue())

    spreadsheet = OpenDocumentSpreadsheet()
    table = Table(name="Grades")
    row = TableRow()
    cell = TableCell(valuetype="string")
    cell.addElement(P(text="ODS cell text"))
    row.addElement(cell)
    table.addElement(row)
    spreadsheet.spreadsheet.addElement(table)
    stream = BytesIO()
    spreadsheet.write(stream)
    sections = extract_document_sections(".ods", stream.getvalue())
    assert sections[0].location == "sheet Grades"
    assert "ODS cell text" in sections[0].text


def test_rejects_zip_path_traversal_and_wrong_signature():
    archive_stream = BytesIO()
    with ZipFile(archive_stream, "w") as archive:
        archive.writestr("../outside.xml", "bad")

    with pytest.raises(DocumentParseError) as error:
        validate_document_content(".docx", archive_stream.getvalue())
    assert error.value.code == "INVALID_CONTAINER_PATH"

    with pytest.raises(DocumentParseError) as error:
        validate_document_content(".pptx", b"not a presentation")
    assert error.value.code == "INVALID_FILE_SIGNATURE"


def test_rejects_office_macro_or_embedded_active_content():
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("word/vbaProject.bin", b"macro")

    with pytest.raises(DocumentParseError) as error:
        validate_document_content(".docx", stream.getvalue())
    assert error.value.code == "ACTIVE_CONTENT_NOT_ALLOWED"
