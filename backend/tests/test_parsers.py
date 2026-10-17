from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from app.parsers import DocumentParseError, extract_document_text, validate_document_content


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
