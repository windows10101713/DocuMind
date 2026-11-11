from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile
import csv
import html
import json
import re
import tomllib

from bs4 import BeautifulSoup
from defusedxml import ElementTree as SafeET
from docx import Document as WordDocument
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader
from striprtf.striprtf import rtf_to_text
import xlrd
import yaml


@dataclass(frozen=True)
class ExtractedSection:
    location: str | None
    text: str


TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".toml", ".xml", ".html", ".htm", ".rtf",
    ".log", ".ini", ".cfg", ".conf", ".properties", ".sql", ".py", ".pyw", ".ipynb",
    ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".java", ".kt", ".kts", ".scala",
    ".go", ".rs", ".c", ".h", ".cc", ".cpp", ".cxx", ".hh", ".hpp", ".hxx",
    ".cs", ".fs", ".fsx", ".vb", ".php", ".rb", ".swift", ".sh", ".bash", ".zsh",
    ".ps1", ".psm1", ".bat", ".cmd", ".css", ".scss", ".sass", ".less", ".vue", ".svelte",
    ".graphql", ".gql", ".proto", ".tf", ".hcl", ".bicep", ".cmake", ".mk", ".diff",
    ".patch", ".tex", ".bib", ".adoc", ".org",
    ".astro", ".bazel", ".bzl", ".cabal", ".clj", ".cljs", ".cljc", ".dart", ".elm",
    ".erl", ".ex", ".exs", ".fish", ".gradle", ".graphqls", ".groovy", ".hrl", ".hs",
    ".jl", ".lhs", ".lua", ".m", ".mm", ".ml", ".mli", ".mod", ".nix", ".pas",
    ".pl", ".pm", ".pp", ".purs", ".r", ".sol", ".sum", ".sv", ".tfvars", ".v",
    ".vhd", ".vhdl", ".zig",
}
OFFICE_ZIP_EXTENSIONS = {".docx", ".pptx", ".xlsx", ".odt", ".ods", ".odp", ".epub"}
LEGACY_EXCEL_EXTENSIONS = {".xls"}
DOCUMENT_EXTENSIONS = TEXT_EXTENSIONS | OFFICE_ZIP_EXTENSIONS | LEGACY_EXCEL_EXTENSIONS | {".pdf"}
MAX_CONTAINER_ENTRIES = 3000
MAX_CONTAINER_UNCOMPRESSED_BYTES = 250 * 1024 * 1024
MAX_CONTAINER_RATIO = 200
MAX_PDF_PAGES = 500
MAX_PRESENTATION_SLIDES = 500
MAX_SPREADSHEET_CELLS = 100_000
MAX_SPREADSHEET_SHEETS = 100
MAX_SECTION_CHARS = 2_000_000
MAX_NOTEBOOK_CELLS = 10_000


class DocumentParseError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code = code
        self.message = message


def supported_document_extension(extension: str) -> bool:
    return extension.lower() in DOCUMENT_EXTENSIONS


def _safe_member_name(name: str) -> bool:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    return (
        bool(normalized)
        and not normalized.startswith("/")
        and not re.match(r"^[A-Za-z]:", normalized)
        and ".." not in path.parts
        and "" not in path.parts
    )


def validate_document_content(extension: str, content: bytes) -> None:
    extension = extension.lower()
    if extension not in DOCUMENT_EXTENSIONS:
        raise DocumentParseError("UNSUPPORTED_FILE_TYPE", "지원하지 않는 문서 형식입니다.")
    if not content:
        raise DocumentParseError("EMPTY_DOCUMENT", "빈 파일은 업로드할 수 없습니다.")

    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise DocumentParseError("INVALID_FILE_SIGNATURE", "PDF 시그니처가 올바르지 않습니다.")
        return
    if extension == ".xls":
        if not content.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
            raise DocumentParseError("INVALID_FILE_SIGNATURE", "XLS 파일 시그니처가 올바르지 않습니다.")
        return
    if extension == ".rtf":
        if not content.lstrip().startswith(b"{\\rtf"):
            raise DocumentParseError("INVALID_FILE_SIGNATURE", "RTF 파일 시그니처가 올바르지 않습니다.")
        return
    if extension in OFFICE_ZIP_EXTENSIONS:
        try:
            with ZipFile(BytesIO(content)) as archive:
                entries = archive.infolist()
                if len(entries) > MAX_CONTAINER_ENTRIES:
                    raise DocumentParseError("TOO_MANY_CONTAINER_ENTRIES", "문서 내부 항목 수가 안전 한도를 초과했습니다.")
                total_size = 0
                names = set()
                for entry in entries:
                    if not _safe_member_name(entry.filename):
                        raise DocumentParseError("INVALID_CONTAINER_PATH", "문서 내부에 안전하지 않은 경로가 포함되어 있습니다.")
                    if entry.is_dir():
                        continue
                    lowered_name = entry.filename.lower()
                    unsafe_markers = ("vbaproject.bin", "/embeddings/", "/activex/", "/externallinks/")
                    if any(marker in lowered_name for marker in unsafe_markers) or lowered_name.endswith("/oleobject.bin"):
                        raise DocumentParseError("ACTIVE_CONTENT_NOT_ALLOWED", "매크로, OLE 임베딩, ActiveX, 외부 링크가 포함된 문서는 처리하지 않습니다.")
                    names.add(entry.filename)
                    total_size += entry.file_size
                    if total_size > MAX_CONTAINER_UNCOMPRESSED_BYTES:
                        raise DocumentParseError("CONTAINER_EXPANSION_LIMIT", "문서 내부 압축 해제 크기가 한도를 초과했습니다.")
                    if entry.file_size and (entry.compress_size == 0 or entry.file_size / entry.compress_size > MAX_CONTAINER_RATIO):
                        raise DocumentParseError("CONTAINER_RATIO_LIMIT", "문서 내부 압축률이 안전 한도를 초과했습니다.")
                required_members = {
                    ".docx": "word/document.xml",
                    ".pptx": "ppt/presentation.xml",
                    ".xlsx": "xl/workbook.xml",
                    ".odt": "content.xml",
                    ".ods": "content.xml",
                    ".odp": "content.xml",
                    ".epub": "META-INF/container.xml",
                }
                if required_members[extension] not in names:
                    raise DocumentParseError("INVALID_FILE_SIGNATURE", "확장자에 맞는 문서 내부 구조가 없습니다.")
                expected_mimetype = {
                    ".odt": b"application/vnd.oasis.opendocument.text",
                    ".ods": b"application/vnd.oasis.opendocument.spreadsheet",
                    ".odp": b"application/vnd.oasis.opendocument.presentation",
                    ".epub": b"application/epub+zip",
                }.get(extension)
                if expected_mimetype and archive.read("mimetype") != expected_mimetype:
                    raise DocumentParseError("INVALID_FILE_SIGNATURE", "컨테이너 mimetype이 확장자와 일치하지 않습니다.")
        except BadZipFile as exception:
            raise DocumentParseError("INVALID_FILE_SIGNATURE", "Office/전자책 파일 컨테이너가 올바른 ZIP 형식이 아닙니다.") from exception
        return

    if b"\x00" in content:
        raise DocumentParseError("BINARY_CONTENT_NOT_ALLOWED", "텍스트 문서에 바이너리 데이터가 포함되어 있습니다.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exception:
        raise DocumentParseError("INVALID_TEXT_ENCODING", "텍스트 파일은 UTF-8 인코딩이어야 합니다.") from exception
    if extension == ".ipynb":
        try:
            notebook = json.loads(text)
        except json.JSONDecodeError as exception:
            raise DocumentParseError("INVALID_NOTEBOOK", "Jupyter 노트북 JSON 구조가 올바르지 않습니다.") from exception
        if not isinstance(notebook, dict) or not isinstance(notebook.get("cells"), list):
            raise DocumentParseError("INVALID_NOTEBOOK", "Jupyter 노트북에 cells 목록이 없습니다.")
        if len(notebook["cells"]) > MAX_NOTEBOOK_CELLS:
            raise DocumentParseError("TOO_MANY_NOTEBOOK_CELLS", "노트북은 최대 10,000개 셀까지 지원합니다.")


def _read_text(content: bytes) -> str:
    return content.decode("utf-8-sig")


def _html_text(content: bytes) -> str:
    soup = BeautifulSoup(_read_text(content), "html.parser")
    for element in soup(["script", "style", "noscript", "template"]):
        element.decompose()
    return soup.get_text("\n", strip=True)


def _xml_text(content: bytes) -> str:
    root = SafeET.fromstring(content)
    return "\n".join(value.strip() for value in root.itertext() if value and value.strip())


def _csv_text(content: bytes, delimiter: str) -> str:
    rows = csv.reader(StringIO(_read_text(content)), delimiter=delimiter)
    return "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)


def _docx_sections(content: bytes) -> list[ExtractedSection]:
    document = WordDocument(BytesIO(content))
    sections: list[ExtractedSection] = []
    for index, paragraph in enumerate(document.paragraphs, start=1):
        if paragraph.text.strip():
            sections.append(ExtractedSection(f"paragraph {index}", paragraph.text.strip()))
    for table_index, table in enumerate(document.tables, start=1):
        for row_index, row in enumerate(table.rows, start=1):
            text = " | ".join(cell.text.strip() for cell in row.cells)
            if text.strip(" |"):
                sections.append(ExtractedSection(f"table {table_index}, row {row_index}", text))
    return sections


def _pptx_sections(content: bytes) -> list[ExtractedSection]:
    presentation = Presentation(BytesIO(content))
    if len(presentation.slides) > MAX_PRESENTATION_SLIDES:
        raise DocumentParseError("TOO_MANY_SLIDES", "프레젠테이션은 최대 500개 슬라이드까지 지원합니다.")
    sections = []
    for slide_number, slide in enumerate(presentation.slides, start=1):
        parts = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                parts.extend(paragraph.text for paragraph in shape.text_frame.paragraphs if paragraph.text.strip())
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        text = "\n".join(parts).strip()
        if text:
            sections.append(ExtractedSection(f"slide {slide_number}", text))
    return sections


def _xlsx_sections(content: bytes) -> list[ExtractedSection]:
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        if len(workbook.worksheets) > MAX_SPREADSHEET_SHEETS:
            raise DocumentParseError("TOO_MANY_SHEETS", "스프레드시트는 최대 100개 시트까지 지원합니다.")
        sections = []
        cell_count = 0
        for sheet in workbook.worksheets:
            lines = []
            for row_number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                cells = ["" if value is None else str(value) for value in row]
                cell_count += len(cells)
                if cell_count > MAX_SPREADSHEET_CELLS:
                    raise DocumentParseError("TOO_MANY_CELLS", "스프레드시트 셀 수가 100,000개를 초과했습니다.")
                if any(value.strip() for value in cells):
                    lines.append(f"row {row_number}: " + " | ".join(cells))
            if lines:
                sections.append(ExtractedSection(f"sheet {sheet.title}", "\n".join(lines)))
        return sections
    finally:
        workbook.close()


def _xls_sections(content: bytes) -> list[ExtractedSection]:
    workbook = xlrd.open_workbook(file_contents=content, on_demand=True)
    try:
        if workbook.nsheets > MAX_SPREADSHEET_SHEETS:
            raise DocumentParseError("TOO_MANY_SHEETS", "스프레드시트는 최대 100개 시트까지 지원합니다.")
        sections = []
        cell_count = 0
        for sheet in workbook.sheets():
            lines = []
            for row_number in range(sheet.nrows):
                values = [str(sheet.cell_value(row_number, column)) for column in range(sheet.ncols)]
                cell_count += len(values)
                if cell_count > MAX_SPREADSHEET_CELLS:
                    raise DocumentParseError("TOO_MANY_CELLS", "스프레드시트 셀 수가 100,000개를 초과했습니다.")
                if any(value.strip() for value in values):
                    lines.append(f"row {row_number + 1}: " + " | ".join(values))
            if lines:
                sections.append(ExtractedSection(f"sheet {sheet.name}", "\n".join(lines)))
        return sections
    finally:
        workbook.release_resources()


def _odf_sections(content: bytes, extension: str) -> list[ExtractedSection]:
    from odf.opendocument import load
    from odf.table import Table, TableCell, TableRow
    from odf.teletype import extractText
    from odf.text import H, P

    document = load(BytesIO(content))
    if extension == ".ods":
        sections = []
        for table in document.getElementsByType(Table):
            lines = []
            for row_number, row in enumerate(table.getElementsByType(TableRow), start=1):
                cells = [extractText(cell).strip() for cell in row.getElementsByType(TableCell)]
                if any(cells):
                    lines.append(f"row {row_number}: " + " | ".join(cells))
            if lines:
                sections.append(ExtractedSection(f"sheet {table.getAttribute('name') or 'sheet'}", "\n".join(lines)))
        return sections
    paragraphs = []
    for element in document.getElementsByType(H) + document.getElementsByType(P):
        text = extractText(element).strip()
        if text:
            paragraphs.append(text)
    return [ExtractedSection("document", "\n".join(paragraphs))] if paragraphs else []


def _epub_sections(content: bytes) -> list[ExtractedSection]:
    with ZipFile(BytesIO(content)) as archive:
        sections = []
        html_names = [name for name in archive.namelist() if name.lower().endswith((".xhtml", ".html", ".htm"))]
        for index, name in enumerate(html_names[:MAX_CONTAINER_ENTRIES], start=1):
            sections.append(ExtractedSection(f"chapter {index}", _html_text(archive.read(name))))
        return sections


def _notebook_sections(content: bytes) -> list[ExtractedSection]:
    notebook = json.loads(_read_text(content))
    sections = []
    for cell_number, cell in enumerate(notebook["cells"], start=1):
        if not isinstance(cell, dict):
            continue
        cell_type = cell.get("cell_type", "cell")
        if cell_type not in {"markdown", "code", "raw"}:
            continue
        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(part for part in source if isinstance(part, str))
        if isinstance(source, str) and source.strip():
            sections.append(ExtractedSection(f"cell {cell_number} ({cell_type})", source.strip()))
    return sections


def extract_document_sections(extension: str, content: bytes) -> list[ExtractedSection]:
    extension = extension.lower()
    validate_document_content(extension, content)
    if extension in {".pdf"}:
        reader = PdfReader(BytesIO(content))
        if len(reader.pages) > MAX_PDF_PAGES:
            raise DocumentParseError("TOO_MANY_PDF_PAGES", "PDF는 최대 500페이지까지 지원합니다.")
        return [ExtractedSection(f"page {page_number}", page.extract_text() or "") for page_number, page in enumerate(reader.pages, start=1)]
    if extension in TEXT_EXTENSIONS - {".csv", ".tsv", ".html", ".htm", ".xml", ".rtf", ".ipynb"}:
        text = _read_text(content)
        if extension == ".json":
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        elif extension == ".jsonl":
            values = [json.loads(line) for line in text.splitlines() if line.strip()]
            text = "\n".join(json.dumps(value, ensure_ascii=False) for value in values)
        elif extension in {".yaml", ".yml"}:
            text = yaml.safe_dump(yaml.safe_load(text), allow_unicode=True, sort_keys=False)
        elif extension == ".toml":
            text = json.dumps(tomllib.loads(text), ensure_ascii=False, indent=2)
        return [ExtractedSection(None, text)]
    if extension in {".csv", ".tsv"}:
        return [ExtractedSection(None, _csv_text(content, "," if extension == ".csv" else "\t"))]
    if extension in {".html", ".htm"}:
        return [ExtractedSection(None, _html_text(content))]
    if extension == ".xml":
        return [ExtractedSection(None, _xml_text(content))]
    if extension == ".rtf":
        return [ExtractedSection(None, rtf_to_text(_read_text(content)))]
    if extension == ".docx":
        return _docx_sections(content)
    if extension == ".pptx":
        return _pptx_sections(content)
    if extension == ".xlsx":
        return _xlsx_sections(content)
    if extension == ".xls":
        return _xls_sections(content)
    if extension in {".odt", ".ods", ".odp"}:
        return _odf_sections(content, extension)
    if extension == ".epub":
        return _epub_sections(content)
    if extension == ".ipynb":
        return _notebook_sections(content)
    raise DocumentParseError("UNSUPPORTED_FILE_TYPE", "지원하지 않는 문서 형식입니다.")


def extract_document_text(extension: str, content: bytes) -> str:
    sections = extract_document_sections(extension, content)
    return "\n\n".join(
        f"[{section.location}]\n{section.text}" if section.location else section.text
        for section in sections if section.text.strip()
    )[:MAX_SECTION_CHARS]
