from dataclasses import asdict, dataclass, field, replace
from io import BytesIO
from pathlib import Path
from uuid import uuid4
import hashlib
import re
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.ai import generate_grounded_answer, generate_workspace_plan
from app.auth import AuthenticatedUser, get_current_user, router as auth_router
from app.parsers import DOCUMENT_EXTENSIONS, TEXT_EXTENSIONS, DocumentParseError, extract_document_sections, validate_document_content
from app.workspaces import router as workspace_router

BASE_DIR = Path(__file__).resolve().parents[1]
STORAGE_DIR = BASE_DIR / "storage"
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
MAX_SEMANTIC_FALLBACK_CHUNKS = 60
MAX_SOURCE_EXCERPT_CHARS = 900
MAX_DOCUMENT_EDIT_BYTES = 512 * 1024
MAX_DOCUMENT_EDIT_CHARS = 60_000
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
    words = re.findall(r"\S+", text)
    if not words:
        return []
    chunk_size = 180
    overlap = 30
    chunks = []
    start = 0
    index = 0
    while start < len(words):
        content = " ".join(words[start:start + chunk_size]).strip()
        if content:
            chunks.append(Chunk(
                id=f"{document_id}-{index}",
                content=content,
                page_number=page_number,
                chunk_index=index,
                location=location,
            ))
        start += chunk_size - overlap
        index += 1
    return chunks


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


@app.post("/api/documents", status_code=201)
async def upload_document(file: UploadFile = File(...), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    original_name = file.filename or ""
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise error("UNSUPPORTED_FILE_TYPE", "PDF 또는 Markdown 파일만 업로드할 수 있습니다.", 400)
    if len([document for document in DOCUMENTS.values() if document.user_id == user.id]) >= MAX_DOCUMENTS_PER_USER:
        raise error("DOCUMENT_LIMIT_REACHED", "사용자당 문서는 최대 50개까지 등록할 수 있습니다.", 409)

    content = await file.read(MAX_FILE_SIZE + 1)
    if not content:
        raise error("EMPTY_DOCUMENT", "빈 파일은 업로드할 수 없습니다.", 400)
    if len(content) > MAX_FILE_SIZE:
        raise error("FILE_TOO_LARGE", "파일 크기는 50MB 이하여야 합니다.", 413)
    if file.content_type not in ALLOWED_MIME_TYPES.get(extension, set()):
        if file.content_type not in GENERIC_MIME_TYPES:
            raise error("INVALID_MIME_TYPE", "파일 형식과 MIME 타입이 일치하지 않습니다.", 400)
    if not has_valid_signature(extension, content):
        try:
            validate_document_content(extension, content)
        except DocumentParseError as exception:
            raise error(exception.code, exception.message, 400) from exception

    digest = hashlib.sha256(content).hexdigest()
    if any(document.sha256 == digest and document.user_id == user.id for document in DOCUMENTS.values()):
        raise error("DUPLICATE_DOCUMENT", "동일한 파일이 이미 등록되어 있습니다.", 409)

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


@app.delete("/api/documents/{document_id}")
def delete_document(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, str]:
    document = get_document(document_id, user.id)
    DOCUMENTS.pop(document.id, None)
    document_path = Path(document.storage_path)
    if document_path.exists():
        document_path.unlink()
    if document_path.parent.exists():
        document_path.parent.rmdir()
    return {"id": document_id, "status": "deleted"}


@app.post("/api/documents/{document_id}/retry")
def retry_document(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    document = get_document(document_id, user.id)
    content = Path(document.storage_path).read_bytes()
    process_document(document, content)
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
        raise error("DOCUMENT_EDIT_CONTEXT_TOO_LARGE", "수정 대상은 추출 텍스트 60,000자 이하만 지원합니다.", 413)

    constrained_prompt = (
        f"{request.prompt}\n\nReturn exactly one write operation for the supplied path ({ai_path}) "
        "with the complete revised file content. Do not create or delete any other files."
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
        if (
            isinstance(operation, dict)
            and operation.get("operation") == "write"
            and operation.get("path") == ai_path
            and isinstance(operation.get("content"), str)
        ):
            proposed_content = operation["content"]
            reason = str(operation.get("reason", ""))[:500]
            break

    if proposed_content is not None and len(proposed_content.encode("utf-8")) > MAX_DOCUMENT_EDIT_BYTES:
        raise error("EDIT_TOO_LARGE", "수정 제안은 UTF-8 기준 512KB까지 허용됩니다.", 413)

    change_id = str(uuid4())
    operations = []
    if proposed_content is not None:
        operations.append({
            "operation": "write",
            "mode": mode,
            "path": target_filename,
            "content": proposed_content,
            "before_content": source_text[:12_000],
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
    all_chunks = []
    for document in DOCUMENTS.values():
        if document.user_id != user.id or document.status != "ready":
            continue
        for chunk in document.chunks:
            chunk_terms = set(re.findall(r"[\w가-힣]{2,}", chunk.content.lower()))
            matched = len(terms & chunk_terms)
            score = min(0.99, (matched / max(len(terms), 1))) if matched else 0.0
            all_chunks.append((score, document.created_at, chunk, document))

    lexical = [item for item in all_chunks if item[0] > 0]
    lexical.sort(key=lambda item: (item[0], item[1]), reverse=True)
    if lexical:
        candidate_chunks = lexical[:5]
    else:
        # Semantic fallback: give Azure OpenAI a small, bounded set even when wording differs.
        # This lets the model judge relevance instead of returning Sources (0) immediately.
        all_chunks.sort(key=lambda item: (item[1], -item[2].chunk_index), reverse=True)
        candidate_chunks = all_chunks[:MAX_SEMANTIC_FALLBACK_CHUNKS]

    candidate_sources = []
    for score, _, chunk, document in candidate_chunks:
        candidate_sources.append({
            "document_id": document.id,
            "filename": document.filename,
            "page_number": chunk.page_number,
            "location": chunk.location,
            "chunk_id": chunk.id,
            "score": round(score, 3),
            "excerpt": chunk.content[:MAX_SOURCE_EXCERPT_CHARS],
        })

    answer = "업로드된 문서에서 답변의 근거를 찾지 못했습니다."
    sources = []
    if candidate_sources:
        try:
            ai_result = generate_grounded_answer(request.question, candidate_sources)
        except Exception:
            ai_result = None

        if ai_result is not None:
            selected_ids = set(ai_result["source_ids"])
            sources = [source for source in candidate_sources if source["chunk_id"] in selected_ids]
            if sources:
                answer = ai_result["answer"]
            else:
                answer = "업로드된 문서에서 이 질문을 뒷받침하는 근거를 찾지 못했습니다."
        elif lexical:
            sources = candidate_sources
            excerpts = [f"[{source['filename']}] {source['excerpt'][:260]}" for source in sources]
            answer = "문서에서 다음 근거를 찾았습니다.\n\n" + "\n\n".join(excerpts)

    conversation = ConversationRecord(
        id=str(uuid4()),
        user_id=user.id,
        question=request.question,
        answer=answer,
        sources=sources,
    )
    CONVERSATIONS[conversation.id] = conversation
    return {"id": conversation.id, "question": request.question, "answer": answer, "sources": sources, "grounded": bool(sources)}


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
    return {"id": conversation_id, "feedback": conversation.feedback}
