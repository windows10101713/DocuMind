from dataclasses import asdict, dataclass, field, replace
from io import BytesIO
from pathlib import Path
from threading import RLock
from uuid import uuid4
import hashlib
import json
import logging
import os
import re
import shutil
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.ai import generate_grounded_answer, generate_workspace_plan
from app.auth import (
    AuthenticatedUser,
    get_current_user,
    purge_expired_guest_accounts,
    register_guest_purge_handler,
    router as auth_router,
)
from app.help_content import ERROR_GUIDE, SAFETY_LIMITS
from app.parsers import DOCUMENT_EXTENSIONS, TEXT_EXTENSIONS, DocumentParseError, extract_document_sections, validate_document_content
from app.text_edits import apply_text_patches
from app.workspaces import purge_workspaces_for_users, router as workspace_router

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("DOCUMIND_DATA_DIR", str(BASE_DIR)))
STORAGE_DIR = DATA_DIR / "storage"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = DOCUMENT_EXTENSIONS
ALLOWED_MIME_TYPES = {
    ".pdf": {"application/pdf"},
    ".md": {"text/markdown", "text/plain"},
    ".markdown": {"text/markdown", "text/plain"},
    ".txt": {"text/plain"},
    ".rst": {"text/x-rst", "text/plain"},
    ".csv": {"text/csv", "application/vnd.ms-excel", "text/plain"},
    ".tsv": {"text/tab-separated-values", "text/plain"},
    ".json": {"application/json", "text/json", "text/plain"},
    ".jsonl": {"application/x-ndjson", "application/json", "text/plain"},
    ".yaml": {"application/yaml", "text/yaml", "text/plain"},
    ".yml": {"application/yaml", "text/yaml", "text/plain"},
    ".toml": {"application/toml", "text/plain"},
    ".xml": {"application/xml", "text/xml", "text/plain"},
    ".html": {"text/html", "application/xhtml+xml", "text/plain"},
    ".htm": {"text/html", "application/xhtml+xml", "text/plain"},
    ".rtf": {"application/rtf", "text/rtf", "text/plain"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/zip"},
    ".pptx": {"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    ".xls": {"application/vnd.ms-excel", "application/octet-stream"},
    ".odt": {"application/vnd.oasis.opendocument.text", "application/zip"},
    ".ods": {"application/vnd.oasis.opendocument.spreadsheet", "application/zip"},
    ".odp": {"application/vnd.oasis.opendocument.presentation", "application/zip"},
    ".epub": {"application/epub+zip", "application/epub", "application/zip"},
}
GENERIC_MIME_TYPES = {"application/octet-stream", "binary/octet-stream"}
MAX_FILE_SIZE = 50 * 1024 * 1024
MAX_DOCUMENTS_PER_USER = 50
VECTOR_SCORE_THRESHOLD = 0.70
MAX_QA_CONTEXT_CHARS = 40_000
CHUNK_SIZE_CHARS = 1800
CHUNK_OVERLAP_CHARS = 240
MAX_SOURCE_EXCERPT_CHARS = CHUNK_SIZE_CHARS
MAX_DOCUMENT_EDIT_BYTES = 1024 * 1024
MAX_DOCUMENT_EDIT_CHARS = 1_048_576
IN_PLACE_EDIT_EXTENSIONS = TEXT_EXTENSIONS - {".rtf"}

app = FastAPI(title="DocuMind API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(workspace_router)


@dataclass
class Chunk:
    id: str
    content: str
    page_number: int | None = None
    chunk_index: int = 0
    location: str | None = None


@dataclass
class DocumentRecord:
    id: str
    user_id: str
    filename: str
    file_type: str
    file_size: int
    sha256: str
    storage_path: str
    status: str = "uploaded"
    error_code: str | None = None
    error_message: str | None = None
    extracted_text: str = ""
    chunks: list[Chunk] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    processed_at: str | None = None


@dataclass
class ConversationRecord:
    id: str
    user_id: str
    question: str
    answer: str
    sources: list[dict]
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    feedback: dict | None = None


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    document_id: str | None = None


class FeedbackRequest(BaseModel):
    rating: str = Field(pattern="^(up|down)$")
    comment: str | None = Field(default=None, max_length=500)


class DocumentEditRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=3000)


class ConfirmDocumentEditRequest(BaseModel):
    confirm: bool


DOCUMENTS: dict[str, DocumentRecord] = {}
CONVERSATIONS: dict[str, ConversationRecord] = {}
DOCUMENT_CHANGESETS: dict[str, dict] = {}
_APP_STATE_LOCK = RLock()


def save_app_state() -> None:
    with _APP_STATE_LOCK:
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        state_path = STORAGE_DIR / "documind-state.json"
        state = {
            "documents": [asdict(document) for document in DOCUMENTS.values()],
            "conversations": [asdict(conversation) for conversation in CONVERSATIONS.values()],
        }
        temporary_path = state_path.with_name(f".{state_path.name}.{uuid4().hex}.tmp")
        temporary_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        temporary_path.replace(state_path)


def load_app_state() -> None:
    state_path = STORAGE_DIR / "documind-state.json"
    if not state_path.is_file():
        return
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        documents = {}
        for item in state.get("documents", []):
            record = dict(item)
            record["chunks"] = [Chunk(**chunk) for chunk in record.get("chunks", [])]
            document = DocumentRecord(**record)
            if Path(document.storage_path).is_file():
                documents[document.id] = document
        conversations = {
            item["id"]: ConversationRecord(**item)
            for item in state.get("conversations", [])
        }
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exception:
        raise RuntimeError("DocuMind persistent state could not be loaded safely.") from exception
    with _APP_STATE_LOCK:
        DOCUMENTS.clear()
        DOCUMENTS.update(documents)
        CONVERSATIONS.clear()
        CONVERSATIONS.update(conversations)


def purge_guest_data(user_ids: set[str]) -> None:
    with _APP_STATE_LOCK:
        document_ids = {document.id for document in DOCUMENTS.values() if document.user_id in user_ids}
        for document_id in document_ids:
            document = DOCUMENTS.pop(document_id)
            user_root = (STORAGE_DIR / document.user_id).resolve()
            document_root = (user_root / document.id).resolve()
            if user_root.parent == STORAGE_DIR.resolve() and document_root.parent == user_root and not document_root.is_symlink():
                if document_root.is_dir():
                    shutil.rmtree(document_root)
        for conversation_id, conversation in list(CONVERSATIONS.items()):
            if conversation.user_id in user_ids:
                CONVERSATIONS.pop(conversation_id)
        for user_id in user_ids:
            user_root = STORAGE_DIR / user_id
            if user_root.is_dir() and not user_root.is_symlink() and user_root.resolve().parent == STORAGE_DIR.resolve():
                shutil.rmtree(user_root)
        purge_workspaces_for_users(user_ids)
        save_app_state()


register_guest_purge_handler(purge_guest_data)
load_app_state()
purge_expired_guest_accounts()


def error(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def has_valid_signature(extension: str, content: bytes) -> bool:
    try:
        validate_document_content(extension, content)
        return True
    except DocumentParseError:
        return False


def serialize_chunk(chunk: Chunk, document: DocumentRecord) -> dict:
    return {
        "id": chunk.id,
        "content": chunk.content,
        "page_number": chunk.page_number,
        "chunk_index": chunk.chunk_index,
        "location": chunk.location,
        "filename": document.filename,
    }


def serialize_document(document: DocumentRecord) -> dict:
    return {
        "id": document.id,
        "filename": document.filename,
        "file_type": document.file_type,
        "file_size": document.file_size,
        "sha256": document.sha256,
        "status": document.status,
        "error_code": document.error_code,
        "error_message": document.error_message,
        "chunk_count": len(document.chunks),
        "created_at": document.created_at,
        "processed_at": document.processed_at,
    }


def split_text(text: str, document_id: str, page_number: int | None = None, location: str | None = None) -> list[Chunk]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= CHUNK_SIZE_CHARS:
        return [Chunk(
            id=f"{document_id}-0",
            content=text,
            page_number=page_number,
            chunk_index=0,
            location=location,
        )]

    chunks: list[Chunk] = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE_CHARS, len(text))
        if end < len(text):
            boundary_start = start + CHUNK_SIZE_CHARS // 2
            newline = text.rfind("\n", boundary_start, end)
            whitespace = max(text.rfind(" ", boundary_start, end), text.rfind("\t", boundary_start, end))
            if newline >= boundary_start:
                end = newline + 1
            elif whitespace >= boundary_start:
                end = whitespace + 1

        content = text[start:end].strip()
        if content:
            chunks.append(Chunk(
                id=f"{document_id}-{len(chunks)}",
                content=content,
                page_number=page_number,
                chunk_index=len(chunks),
                location=location,
            ))
        if end >= len(text):
            break

        next_start = max(start + 1, end - CHUNK_OVERLAP_CHARS)
        next_newline = text.find("\n", next_start, end)
        next_space = text.find(" ", next_start, end)
        next_tab = text.find("\t", next_start, end)
        next_breaks = [position for position in (next_newline, next_space, next_tab) if position >= 0]
        start = min(next_breaks) + 1 if next_breaks else end
    return chunks


def build_source_excerpt(text: str) -> str:
    if len(text) <= MAX_SOURCE_EXCERPT_CHARS:
        return text
    marker = "..."
    head_length = (MAX_SOURCE_EXCERPT_CHARS - len(marker)) // 2
    tail_length = MAX_SOURCE_EXCERPT_CHARS - len(marker) - head_length
    return f"{text[:head_length]}{marker}{text[-tail_length:]}"


def _evenly_spaced(items: list, count: int) -> list:
    if count <= 0 or not items:
        return []
    if count >= len(items):
        return items
    if count == 1:
        return [items[len(items) // 2]]
    return [items[round(index * (len(items) - 1) / (count - 1))] for index in range(count)]


def select_question_chunks(chunks: list[tuple], max_chars: int = MAX_QA_CONTEXT_CHARS) -> list[tuple]:
    if sum(len(item[2].content) for item in chunks) <= max_chars:
        return chunks

    selected: dict[int, tuple] = {}
    total_chars = 0

    def add(index: int) -> bool:
        nonlocal total_chars
        if index in selected:
            return True
        item = chunks[index]
        item_chars = len(item[2].content)
        if total_chars + item_chars > max_chars:
            return False
        selected[index] = item
        total_chars += item_chars
        return True

    add(0)
    if len(chunks) > 1:
        add(len(chunks) - 1)

    remaining = [index for index in range(1, len(chunks) - 1) if index not in selected]
    slots = max(1, (max_chars - total_chars) // CHUNK_SIZE_CHARS)
    lexical_groups: dict[float, list[int]] = {}
    for index in remaining:
        score = chunks[index][0]
        if score > 0:
            lexical_groups.setdefault(score, []).append(index)

    if lexical_groups:
        for score in sorted(lexical_groups, reverse=True):
            group = lexical_groups[score]
            group_slots = min(len(group), slots)
            for index in _evenly_spaced(group, group_slots):
                if add(index):
                    slots = max(0, (max_chars - total_chars) // CHUNK_SIZE_CHARS)
            if slots <= 0:
                break
    else:
        for index in _evenly_spaced(remaining, slots):
            add(index)

    if total_chars < max_chars:
        fallback = sorted(remaining, key=lambda index: (chunks[index][0], -index), reverse=True)
        for index in fallback:
            if not add(index) and total_chars >= max_chars:
                break

    return [selected[index] for index in sorted(selected)]


def extract_text(document: DocumentRecord, content: bytes) -> list[Chunk]:
    sections = extract_document_sections(f".{document.file_type.lower()}", content)
    chunks: list[Chunk] = []
    text_sections = []
    for section_index, section in enumerate(sections):
        section_text = section.text.strip()
        if not section_text:
            continue
        text_sections.append(f"[{section.location}]\n{section_text}" if section.location else section_text)
        page_number = None
        if section.location and section.location.startswith("page "):
            try:
                page_number = int(section.location.removeprefix("page "))
            except ValueError:
                pass
        section_chunks = split_text(section_text, document.id, page_number, section.location)
        for chunk in section_chunks:
            chunk.chunk_index = len(chunks)
            chunk.id = f"{document.id}-{chunk.chunk_index}"
            chunks.append(chunk)
    document.extracted_text = "\n\n".join(text_sections)
    return chunks


def process_document(document: DocumentRecord, content: bytes) -> None:
    document.status = "processing"
    try:
        chunks = extract_text(document, content)
        if not document.extracted_text.strip():
            raise ValueError("EMPTY_DOCUMENT")
        document.chunks = chunks
        document.status = "ready"
        document.error_code = None
        document.error_message = None
        document.processed_at = now_iso()
    except Exception as exception:
        document.status = "failed"
        document.error_code = str(exception) or "FILE_PARSE_FAILED"
        document.error_message = "문서에서 검색 가능한 텍스트를 추출하지 못했습니다."
        document.chunks = []


def get_document(document_id: str, user_id: str) -> DocumentRecord:
    document = DOCUMENTS.get(document_id)
    if document is None or document.user_id != user_id:
        raise error("DOCUMENT_NOT_FOUND", "문서를 찾을 수 없습니다.", 404)
    return document


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/capabilities")
def capabilities() -> dict:
    return {
        "document_extensions": sorted(ALLOWED_EXTENSIONS),
        "max_document_size_bytes": MAX_FILE_SIZE,
        "max_documents_per_user": MAX_DOCUMENTS_PER_USER,
        "max_document_edit_bytes": MAX_DOCUMENT_EDIT_BYTES,
        "help_errors": ERROR_GUIDE,
        "safety_limits": SAFETY_LIMITS,
    }


def allowed_document_mime_type(extension: str, mime_type: str | None) -> bool:
    if mime_type in ALLOWED_MIME_TYPES.get(extension, set()) or mime_type in GENERIC_MIME_TYPES:
        return True
    if extension in TEXT_EXTENSIONS and mime_type and mime_type.startswith("text/"):
        return True
    if extension in {".js", ".jsx", ".mjs", ".cjs"} and mime_type in {"application/javascript", "application/x-javascript"}:
        return True
    return extension == ".ipynb" and mime_type == "application/x-ipynb+json"


@app.post("/api/documents", status_code=201)
async def upload_document(response: Response, file: UploadFile = File(...), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    original_name = file.filename or ""
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise error("UNSUPPORTED_FILE_TYPE", "지원하지 않는 형식입니다. 도움말의 지원 파일 형식을 확인하세요.", 400)
    content = await file.read(MAX_FILE_SIZE + 1)
    if not content:
        raise error("EMPTY_DOCUMENT", "빈 파일은 업로드할 수 없습니다.", 400)
    if len(content) > MAX_FILE_SIZE:
        raise error("FILE_TOO_LARGE", "파일 크기는 50MB 이하여야 합니다.", 413)
    if not allowed_document_mime_type(extension, file.content_type):
        raise error("INVALID_MIME_TYPE", "파일 형식과 MIME 타입이 일치하지 않습니다.", 400)
    if not has_valid_signature(extension, content):
        try:
            validate_document_content(extension, content)
        except DocumentParseError as exception:
            raise error(exception.code, exception.message, 400) from exception

    digest = hashlib.sha256(content).hexdigest()
    existing_document = next(
        (document for document in DOCUMENTS.values() if document.sha256 == digest and document.user_id == user.id),
        None,
    )
    if existing_document:
        response.status_code = 200
        return {**serialize_document(existing_document), "already_uploaded": True}

    if len([document for document in DOCUMENTS.values() if document.user_id == user.id]) >= MAX_DOCUMENTS_PER_USER:
        raise error("DOCUMENT_LIMIT_REACHED", "사용자당 문서는 최대 50개까지 등록할 수 있습니다.", 409)

    document_id = str(uuid4())
    document_dir = STORAGE_DIR / user.id / document_id
    document_dir.mkdir(parents=True, exist_ok=False)
    stored_path = document_dir / f"original{extension}"
    stored_path.write_bytes(content)
    document = DocumentRecord(
        id=document_id,
        user_id=user.id,
        filename=original_name,
        file_type=extension.removeprefix("."),
        file_size=len(content),
        sha256=digest,
        storage_path=str(stored_path),
    )
    DOCUMENTS[document_id] = document
    process_document(document, content)
    save_app_state()
    return serialize_document(document)


@app.get("/api/documents")
def list_documents(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    documents = [serialize_document(document) for document in DOCUMENTS.values() if document.user_id == user.id]
    documents.sort(key=lambda document: document["created_at"], reverse=True)
    return {"items": documents, "total": len(documents)}


@app.get("/api/documents/{document_id}")
def document_detail(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    document = get_document(document_id, user.id)
    return {**serialize_document(document), "sources": [serialize_chunk(chunk, document) for chunk in document.chunks]}


@app.get("/api/documents/{document_id}/status")
def document_status(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return serialize_document(get_document(document_id, user.id))


@app.get("/api/documents/{document_id}/download")
def download_document(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> FileResponse:
    document = get_document(document_id, user.id)
    path = Path(document.storage_path)
    if not path.is_file():
        raise error("DOCUMENT_FILE_NOT_FOUND", "다운로드할 원본 파일을 찾을 수 없습니다.", 404)
    return FileResponse(path, filename=document.filename, media_type="application/octet-stream")


@app.delete("/api/documents/{document_id}")
def delete_document(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, str]:
    document = get_document(document_id, user.id)
    DOCUMENTS.pop(document.id, None)
    document_path = Path(document.storage_path)
    if document_path.exists():
        document_path.unlink()
    if document_path.parent.exists():
        document_path.parent.rmdir()
    save_app_state()
    return {"id": document_id, "status": "deleted"}


@app.post("/api/documents/{document_id}/retry")
def retry_document(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    document = get_document(document_id, user.id)
    content = Path(document.storage_path).read_bytes()
    process_document(document, content)
    save_app_state()
    return serialize_document(document)


@app.post("/api/documents/{document_id}/assistant")
def propose_document_edit(
    document_id: str,
    request: DocumentEditRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    document = get_document(document_id, user.id)
    if document.status != "ready":
        raise error("DOCUMENT_NOT_READY", "처리 완료된 문서만 수정할 수 있습니다.", 409)

    original = Path(document.storage_path).read_bytes()
    extension = Path(document.filename).suffix.lower()
    mode = "replace" if extension in IN_PLACE_EDIT_EXTENSIONS else "create_copy"
    if mode == "replace":
        try:
            source_text = original.decode("utf-8-sig")
        except UnicodeDecodeError as exception:
            raise error("DOCUMENT_NOT_EDITABLE", "UTF-8 텍스트 문서만 원본에 수정 내용을 적용할 수 있습니다.", 422) from exception
        ai_path = f"source{extension}"
        target_filename = document.filename
    else:
        source_text = document.extracted_text
        ai_path = "revised.md"
        target_filename = f"{Path(document.filename).stem[:80] or 'document'}-revised-{document.id[:8]}.md"

    if not source_text.strip():
        raise error("EMPTY_DOCUMENT", "수정할 텍스트를 찾지 못했습니다.", 422)
    if len(source_text) > MAX_DOCUMENT_EDIT_CHARS:
        raise error("DOCUMENT_EDIT_CONTEXT_TOO_LARGE", "수정 대상은 추출 텍스트 1,048,576자 이하만 지원합니다.", 413)

    constrained_prompt = (
        f"{request.prompt}\n\nReturn exactly one write operation for the supplied path ({ai_path}) "
        "with the complete revised file content for small files. For large files, return one patch operation "
        "with exact unique find/replacement text pairs so unchanged content is preserved. Do not create or delete other files."
    )
    try:
        plan = generate_workspace_plan(constrained_prompt, [{
            "path": ai_path,
            "content": source_text,
            "sha256": document.sha256,
        }])
    except Exception as exception:
        raise error("AZURE_OPENAI_UNAVAILABLE", "Azure OpenAI 수정안 생성에 실패했습니다.", 502) from exception

    proposed_content = None
    reason = ""
    for operation in plan.get("operations", []):
        if not isinstance(operation, dict) or operation.get("path") != ai_path:
            continue
        reason = str(operation.get("reason", ""))[:500]
        if operation.get("operation") == "write" and isinstance(operation.get("content"), str):
            proposed_content = operation["content"]
            break
        if operation.get("operation") == "patch" and isinstance(operation.get("patches"), list):
            try:
                proposed_content = apply_text_patches(source_text, operation["patches"])
            except ValueError as exception:
                raise error("INVALID_DOCUMENT_EDIT", "수정 패치가 원본 파일과 정확히 일치하지 않습니다. 다시 제안해 주세요.", 422) from exception
            break
        if operation.get("operation") == "patch" and isinstance(operation.get("patches"), list):
            try:
                proposed_content = apply_text_patches(source_text, operation["patches"])
            except ValueError as exception:
                raise error("INVALID_DOCUMENT_EDIT", "수정 패치가 원본 파일과 정확히 일치하지 않습니다. 다시 제안해 주세요.", 422) from exception
            break

    if proposed_content is not None and len(proposed_content.encode("utf-8")) > MAX_DOCUMENT_EDIT_BYTES:
        raise error("EDIT_TOO_LARGE", "수정 제안은 UTF-8 기준 1MB까지 허용됩니다.", 413)

    change_id = str(uuid4())
    operations = []
    if proposed_content is not None:
        operations.append({
            "operation": "write",
            "mode": mode,
            "path": target_filename,
            "content": proposed_content,
            "before_content": source_text[:12_000],
            "source_filename": document.filename,
            "source_sha256": document.sha256,
            "source_size": len(original),
            "target_size": len(proposed_content.encode("utf-8")),
            "target_sha256": hashlib.sha256(proposed_content.encode("utf-8")).hexdigest(),
            "reason": reason,
        })
    changeset = {
        "id": change_id,
        "document_id": document.id,
        "expected_sha256": document.sha256,
        "status": "proposed",
        "operations": operations,
        "created_at": now_iso(),
    }
    DOCUMENT_CHANGESETS[change_id] = changeset
    return {
        "id": change_id,
        "answer": str(plan.get("answer", "수정안을 준비했습니다."))[:6000],
        "mode": mode,
        "operations": operations,
    }


@app.post("/api/documents/{document_id}/changes/{change_id}/apply")
def apply_document_edit(
    document_id: str,
    change_id: str,
    request: ConfirmDocumentEditRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    if not request.confirm:
        raise error("CONFIRMATION_REQUIRED", "문서 수정 적용 확인이 필요합니다.", 400)
    document = get_document(document_id, user.id)
    changeset = DOCUMENT_CHANGESETS.get(change_id)
    if (
        changeset is None
        or changeset["document_id"] != document.id
        or changeset["status"] != "proposed"
    ):
        raise error("CHANGESET_NOT_FOUND", "적용 가능한 문서 수정안을 찾을 수 없습니다.", 404)
    if hashlib.sha256(Path(document.storage_path).read_bytes()).hexdigest() != changeset["expected_sha256"]:
        raise error("DOCUMENT_CHANGED", "수정안 생성 후 원본 파일이 바뀌었습니다. 다시 수정안을 만들어 주세요.", 409)
    if not changeset["operations"]:
        raise error("NO_DOCUMENT_CHANGES", "적용할 문서 수정안이 없습니다.", 400)

    operation = changeset["operations"][0]
    content = operation["content"].encode("utf-8")
    extension = ".md" if operation["mode"] == "create_copy" else Path(document.filename).suffix.lower()
    try:
        validate_document_content(extension, content)
    except DocumentParseError as exception:
        raise error("INVALID_DOCUMENT_EDIT", "수정 결과가 문서 형식에 맞지 않습니다: " + exception.message, 422) from exception

    candidate_id = str(uuid4())
    if operation["mode"] == "replace":
        candidate = replace(document, chunks=[])
        process_document(candidate, content)
        if candidate.status != "ready":
            raise error("INVALID_DOCUMENT_EDIT", "수정 결과에서 검색 가능한 텍스트를 추출하지 못했습니다.", 422)
        target = Path(document.storage_path)
        temporary = target.with_name(f".{target.name}.{candidate_id}.tmp")
        try:
            temporary.write_bytes(content)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        document.file_size = len(content)
        document.sha256 = hashlib.sha256(content).hexdigest()
        document.status = candidate.status
        document.error_code = candidate.error_code
        document.error_message = candidate.error_message
        document.extracted_text = candidate.extracted_text
        document.chunks = candidate.chunks
        document.processed_at = candidate.processed_at
        result_document = document
    else:
        output_id = candidate_id
        output_filename = operation["path"]
        output_directory = STORAGE_DIR / user.id / output_id
        output_directory.mkdir(parents=True, exist_ok=False)
        output_path = output_directory / "original.md"
        output_document = DocumentRecord(
            id=output_id,
            user_id=user.id,
            filename=output_filename,
            file_type="md",
            file_size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_path=str(output_path),
        )
        process_document(output_document, content)
        if output_document.status != "ready":
            output_path.unlink(missing_ok=True)
            output_directory.rmdir()
            raise error("INVALID_DOCUMENT_EDIT", "Markdown 수정본을 처리하지 못했습니다.", 422)
        output_path.write_bytes(content)
        DOCUMENTS[output_id] = output_document
        result_document = output_document

    save_app_state()
    changeset["status"] = "applied"
    changeset["result_document_id"] = result_document.id
    return {
        "id": change_id,
        "status": "applied",
        "mode": operation["mode"],
        "document": serialize_document(result_document),
    }


@app.post("/api/questions")
def ask_question(request: QuestionRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    terms = {term.lower() for term in re.findall(r"[\w가-힣]{2,}", request.question.lower())}
    selected_document = get_document(request.document_id, user.id) if request.document_id else None
    if selected_document and selected_document.status != "ready":
        raise error("DOCUMENT_NOT_READY", "선택한 문서의 처리가 끝난 뒤 질문할 수 있습니다.", 409)
    all_chunks = []
    for document in DOCUMENTS.values():
        if document.user_id != user.id or document.status != "ready":
            continue
        if selected_document and document.id != selected_document.id:
            continue
        for chunk in document.chunks:
            chunk_terms = set(re.findall(r"[\w가-힣]{2,}", chunk.content.lower()))
            matched = len(terms & chunk_terms)
            score = min(0.99, (matched / max(len(terms), 1))) if matched else 0.0
            all_chunks.append((score, document.created_at, chunk, document))

    lexical = [item for item in all_chunks if item[0] > 0]
    document_scores: dict[str, tuple[float, int, str]] = {}
    for score, created_at, _, document in lexical:
        total, hits, _ = document_scores.get(document.id, (0.0, 0, created_at))
        document_scores[document.id] = (total + score, hits + 1, created_at)

    if selected_document:
        selected_document_id = selected_document.id
    elif document_scores:
        selected_document_id = max(
            document_scores,
            key=lambda document_id: document_scores[document_id],
        )
    elif all_chunks:
        selected_document_id = max(all_chunks, key=lambda item: item[1])[3].id
    else:
        selected_document_id = None

    candidate_chunks = [item for item in all_chunks if item[3].id == selected_document_id]
    total_document_chunks = len(candidate_chunks)
    candidate_chunks = select_question_chunks(candidate_chunks)

    candidate_sources = []
    for score, _, chunk, document in candidate_chunks:
        candidate_sources.append({
            "document_id": document.id,
            "filename": document.filename,
            "page_number": chunk.page_number,
            "location": chunk.location,
            "chunk_id": chunk.id,
            "score": round(score, 3),
            "excerpt": build_source_excerpt(chunk.content),
        })

    answer = "업로드된 문서에서 답변의 근거를 찾지 못했습니다."
    sources = []
    if candidate_sources:
        try:
            ai_result = generate_grounded_answer(request.question, candidate_sources)
        except Exception as exception:
            logging.getLogger(__name__).warning(
                "Grounded answer generation failed (%s, status=%s)",
                type(exception).__name__,
                getattr(exception, "status_code", None),
            )
            ai_result = None

        if ai_result is not None:
            selected_ids = set(ai_result["source_ids"])
            sources = [source for source in candidate_sources if source["chunk_id"] in selected_ids]
            if sources:
                answer = ai_result["answer"]
            else:
                answer = "업로드된 문서에서 이 질문을 뒷받침하는 근거를 찾지 못했습니다."
        else:
            logging.getLogger(__name__).warning("Grounded answer generation returned no result")
            answer = "관련 구간 검색은 완료했지만 AI가 답변을 생성하지 못해 답을 보류했습니다. 검색 발췌를 정답으로 간주하지 않았습니다. 잠시 후 다시 시도해 주세요."
            sources = []

    conversation = ConversationRecord(
        id=str(uuid4()),
        user_id=user.id,
        question=request.question,
        answer=answer,
        sources=sources,
    )
    CONVERSATIONS[conversation.id] = conversation
    save_app_state()
    return {
        "id": conversation.id,
        "question": request.question,
        "answer": answer,
        "sources": sources,
        "grounded": bool(sources),
        "context_chunks": {"sent": len(candidate_chunks), "total": total_document_chunks},
    }


@app.get("/api/conversations")
def list_conversations(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    items = [asdict(conversation) for conversation in CONVERSATIONS.values() if conversation.user_id == user.id]
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return {"items": items[:50], "total": len(items)}


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, str]:
    conversation = CONVERSATIONS.get(conversation_id)
    if conversation is None or conversation.user_id != user.id:
        raise error("CONVERSATION_NOT_FOUND", "질문 기록을 찾을 수 없습니다.", 404)
    CONVERSATIONS.pop(conversation_id)
    save_app_state()
    return {"id": conversation_id, "status": "deleted"}


@app.post("/api/conversations/{conversation_id}/feedback")
def add_feedback(
    conversation_id: str,
    request: FeedbackRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    conversation = CONVERSATIONS.get(conversation_id)
    if conversation is None or conversation.user_id != user.id:
        raise error("CONVERSATION_NOT_FOUND", "질문 기록을 찾을 수 없습니다.", 404)
    conversation.feedback = request.model_dump()
    save_app_state()
    return {"id": conversation_id, "feedback": conversation.feedback}


WEB_DIR = BASE_DIR.parent / "web"
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
