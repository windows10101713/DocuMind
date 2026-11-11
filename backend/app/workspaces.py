from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4
import base64
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.ai import generate_workspace_plan
from app.auth import AuthenticatedUser, get_current_user
from app.parsers import DOCUMENT_EXTENSIONS, extract_document_text, validate_document_content
from app.text_edits import apply_text_patches

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])
DATA_DIR = Path(os.getenv("DOCUMIND_DATA_DIR", str(Path(__file__).resolve().parents[1])))
WORKSPACE_ROOT = DATA_DIR / "workspaces"
WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_FOLDER_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_EXPANDED_BYTES = 500 * 1024 * 1024
MAX_WORKSPACE_BYTES = 500 * 1024 * 1024
MAX_FILES_PER_WORKSPACE = 2000
MAX_FOLDER_FILES = 500
MAX_ARCHIVE_RATIO = 100
MAX_EDIT_BYTES = 1024 * 1024
MAX_AI_CONTEXT_CHARS = 1_048_576
MAX_AI_CONTEXT_FILES = 80
MAX_IMAGE_PREVIEW_BYTES = 2 * 1024 * 1024
METADATA_NAME = ".documind-workspace.json"
AUDIT_NAME = ".documind-audit.jsonl"

TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".toml", ".xml", ".html", ".htm", ".css", ".js",
    ".jsx", ".ts", ".tsx", ".mdx", ".mjs", ".cjs", ".vue", ".svelte", ".svg",
    ".map", ".lock", ".gradle", ".dockerfile", ".makefile", ".license", ".notice",
    ".procfile", ".gemfile", ".rakefile", ".justfile", ".py", ".sql", ".sh", ".ps1", ".java", ".go",
    ".rs", ".c", ".h", ".cpp", ".hpp", ".cs", ".php", ".rb", ".properties",
    ".ini", ".conf", ".log", ".gitignore", ".dockerignore", ".env.example", ".gitkeep",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | IMAGE_EXTENSIONS | DOCUMENT_EXTENSIONS
BLOCKED_EXTENSIONS = {
    ".exe", ".dll", ".sys", ".msi", ".com", ".scr", ".bat", ".cmd", ".psm1",
    ".apk", ".deb", ".rpm", ".dmg", ".iso", ".jar", ".class", ".so", ".bin",
}
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
IGNORED_DIRECTORIES = {".git", ".next", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "coverage", "vendor"}
CHANGESETS: dict[str, dict] = {}


class WorkspacePrompt(BaseModel):
    prompt: str = Field(min_length=1, max_length=3000)
    mode: str = Field(default="analysis", pattern="^(analysis|edit)$")


class TextPatch(BaseModel):
    find: str = Field(min_length=1, max_length=MAX_EDIT_BYTES)
    replacement: str = Field(max_length=MAX_EDIT_BYTES)


class ChangeOperation(BaseModel):
    operation: str = Field(pattern="^(write|delete|patch)$")
    path: str = Field(min_length=1, max_length=240)
    content: str | None = Field(default=None, max_length=MAX_EDIT_BYTES)
    patches: list[TextPatch] | None = Field(default=None, max_length=20)
    reason: str = Field(default="", max_length=500)


class ApplyChangesRequest(BaseModel):
    confirm: bool


class DeleteWorkspaceRequest(BaseModel):
    confirm: bool


def fail(code: str, message: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _workspace_id(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exception:
        raise fail("INVALID_WORKSPACE_ID", "작업공간 ID가 올바르지 않습니다.") from exception


def _workspace_path(workspace_id: str, owner_id: str) -> Path:
    normalized = _workspace_id(workspace_id)
    root = (WORKSPACE_ROOT / normalized).resolve()
    if root.parent != WORKSPACE_ROOT.resolve() or not root.is_dir() or root.is_symlink():
        raise fail("WORKSPACE_NOT_FOUND", "작업공간을 찾을 수 없습니다.", 404)
    try:
        metadata = json.loads((root / METADATA_NAME).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exception:
        raise fail("WORKSPACE_NOT_FOUND", "작업공간을 찾을 수 없습니다.", 404) from exception
    if metadata.get("owner_id") != owner_id:
        raise fail("WORKSPACE_NOT_FOUND", "작업공간을 찾을 수 없습니다.", 404)
    return root


def _safe_relative_path(value: str) -> str:
    if not value or "\x00" in value or "\\" in value or len(value) > 240:
        raise fail("INVALID_PATH", "파일 경로 형식이 허용되지 않습니다.")
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise fail("INVALID_PATH", "절대 경로는 사용할 수 없습니다.")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise fail("INVALID_PATH", "상위 폴더 이동 경로는 사용할 수 없습니다.")
    if any(part.endswith((".", " ")) or any(char in part for char in '<>:"|?*') for part in parts):
        raise fail("INVALID_PATH", "운영체제에서 허용되지 않는 파일명이 포함되어 있습니다.")
    if any(part.split(".")[0].upper() in RESERVED_NAMES for part in parts):
        raise fail("INVALID_PATH", "예약된 파일명은 사용할 수 없습니다.")
    if PurePosixPath(value).is_absolute():
        raise fail("INVALID_PATH", "절대 경로는 사용할 수 없습니다.")
    return "/".join(parts)


def _safe_target(root: Path, relative_path: str, create_parent: bool = False) -> Path:
    relative_path = _safe_relative_path(relative_path)
    target = root.joinpath(*relative_path.split("/"))
    resolved_parent = target.parent.resolve()
    if resolved_parent != root.resolve() and root.resolve() not in resolved_parent.parents:
        raise fail("PATH_ESCAPE", "작업공간 밖의 파일에는 접근할 수 없습니다.")
    current = root
    for part in relative_path.split("/")[:-1]:
        current = current / part
        if current.is_symlink():
            raise fail("SYMLINK_NOT_ALLOWED", "심볼릭 링크를 통한 파일 접근은 허용되지 않습니다.")
    if target.is_symlink():
        raise fail("SYMLINK_NOT_ALLOWED", "심볼릭 링크 파일은 허용되지 않습니다.")
    if create_parent:
        target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _validate_file_path(relative_path: str) -> str:
    safe = _safe_relative_path(relative_path)
    if Path(safe).name.lower() in {METADATA_NAME.lower(), AUDIT_NAME.lower()}:
        raise fail("RESERVED_WORKSPACE_FILE", "DocuMind 내부 관리 파일명은 사용할 수 없습니다.")
    extension = _file_extension(safe)
    if extension in BLOCKED_EXTENSIONS or extension not in SUPPORTED_EXTENSIONS:
        raise fail("UNSUPPORTED_WORKSPACE_FILE", f"지원하지 않는 작업 파일 형식입니다: {extension or '(확장자 없음)'}")
    return safe


def _file_extension(relative_path: str) -> str:
    filename = Path(relative_path).name.lower()
    special_names = {
        ".gitignore": ".gitignore", ".dockerignore": ".dockerignore", ".env.example": ".env.example", ".gitkeep": ".gitkeep",
        "dockerfile": ".dockerfile", "makefile": ".makefile", "license": ".license",
        "notice": ".notice", "procfile": ".procfile", "gemfile": ".gemfile",
        "rakefile": ".rakefile", "justfile": ".justfile",
    }
    if filename in special_names:
        return special_names[filename]
    return Path(filename).suffix.lower()


def _validate_file_bytes(relative_path: str, content: bytes) -> None:
    extension = _file_extension(relative_path)
    if extension in DOCUMENT_EXTENSIONS:
        try:
            validate_document_content(extension, content)
        except ValueError as exception:
            code = getattr(exception, "code", "INVALID_DOCUMENT")
            message = getattr(exception, "message", "문서 파일 내용이 확장자와 일치하지 않습니다.")
            raise fail(code, message, 400) from exception
        return
    if not content and extension not in TEXT_EXTENSIONS:
        raise fail("EMPTY_FILE", "빈 파일은 작업공간에 추가할 수 없습니다.")
    if len(content) > MAX_FILE_BYTES:
        raise fail("FILE_TOO_LARGE", "작업 파일은 개별 50MB 이하여야 합니다.", 413)
    if extension == ".pdf" and not content.startswith(b"%PDF-"):
        raise fail("INVALID_FILE_SIGNATURE", "PDF 시그니처가 올바르지 않습니다.")
    signatures = {
        ".png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": content.startswith(b"\xff\xd8\xff"),
        ".jpeg": content.startswith(b"\xff\xd8\xff"),
        ".gif": content.startswith((b"GIF87a", b"GIF89a")),
        ".webp": len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP",
        ".ico": content.startswith(b"\x00\x00\x01\x00"),
    }
    if extension in signatures and not signatures[extension]:
        raise fail("INVALID_FILE_SIGNATURE", "이미지 파일 시그니처가 올바르지 않습니다.")
    if extension in TEXT_EXTENSIONS and b"\x00" in content:
        raise fail("BINARY_CONTENT_NOT_ALLOWED", "바이너리 내용은 작업공간에 저장할 수 없습니다.")


def _metadata(root: Path) -> dict:
    metadata_path = root / METADATA_NAME
    if metadata_path.exists():
        return json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata = {"id": root.name, "name": root.name, "created_at": datetime.now(timezone.utc).isoformat()}
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    return metadata


def _file_entries(root: Path) -> list[dict]:
    entries = []
    for path in root.rglob("*"):
        if path.name in {METADATA_NAME, AUDIT_NAME} or path.is_dir():
            continue
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        entries.append({"path": relative, "size": path.stat().st_size, "extension": path.suffix.lower()})
    entries.sort(key=lambda entry: entry["path"].casefold())
    return entries


def _is_sensitive_path(relative_path: str) -> bool:
    parts = [part.lower() for part in PurePosixPath(relative_path).parts]
    filename = parts[-1] if parts else ""
    if filename == ".env" or filename.startswith(".env."):
        return True
    if filename.startswith(("credentials", "secret")) or filename in {"id_rsa", "id_ed25519"}:
        return True
    if filename.endswith((".pem", ".key", ".pfx", ".p12", ".cer", ".crt")):
        return True
    return any(part in {".ssh", "credentials", "secrets", "private_keys"} for part in parts[:-1])


def _is_ignored_path(relative_path: str) -> bool:
    parts = [part.lower() for part in PurePosixPath(relative_path).parts]
    filename = parts[-1] if parts else ""
    return any(part in IGNORED_DIRECTORIES for part in parts) or filename in {".ds_store", "thumbs.db", "desktop.ini"}


def _redact_secrets(text: str) -> str:
    assignment = re.compile(
        r"(?im)^(\s*[A-Z0-9_]*(?:API[_-]?KEY|SECRET|PASSWORD|TOKEN|CONNECTION[_-]?STRING|CLIENT[_-]?SECRET)[A-Z0-9_]*\s*[:=]\s*)([^\r\n]+)"
    )
    text = assignment.sub(r"\1[REDACTED]", text)
    structured_assignment = re.compile(
        r"(?i)([\"']?[A-Z0-9_.-]*(?:API[_-]?KEY|SECRET|PASSWORD|TOKEN|CONNECTION[_-]?STRING|CLIENT[_-]?SECRET)[\"']?\s*:\s*[\"']?)([^\"'\\s,}]+)"
    )
    text = structured_assignment.sub(r"\1[REDACTED]", text)
    return re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}", r"\1[REDACTED]", text)


def _create_workspace(name: str, owner_id: str) -> tuple[str, Path]:
    workspace_id = str(uuid4())
    root = WORKSPACE_ROOT / workspace_id
    root.mkdir(parents=False, exist_ok=False)
    safe_name = Path(name).name.strip()[:120] or "New workspace"
    (root / METADATA_NAME).write_text(json.dumps({
        "id": workspace_id,
        "name": safe_name,
        "owner_id": owner_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }, ensure_ascii=False), encoding="utf-8")
    return workspace_id, root


def purge_workspaces_for_users(user_ids: set[str]) -> None:
    root_path = WORKSPACE_ROOT.resolve()
    for root in WORKSPACE_ROOT.iterdir():
        if root.is_symlink() or not root.is_dir():
            continue
        resolved_root = root.resolve()
        if resolved_root.parent != root_path:
            continue
        try:
            metadata = json.loads((resolved_root / METADATA_NAME).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if metadata.get("owner_id") in user_ids:
            shutil.rmtree(resolved_root)


def _write_bytes(root: Path, relative_path: str, content: bytes) -> None:
    target = _safe_target(root, relative_path, create_parent=True)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    temporary.write_bytes(content)
    temporary.replace(target)


def _audit(root: Path, event: dict) -> None:
    event["at"] = datetime.now(timezone.utc).isoformat()
    with (root / AUDIT_NAME).open("a", encoding="utf-8") as audit_file:
        audit_file.write(json.dumps(event, ensure_ascii=False) + "\n")


@router.post("", status_code=201)
async def upload_folder(
    files: list[UploadFile] = File(...),
    paths: list[str] = Form(...),
    name: str = Form(default="Uploaded folder"),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    if len(files) != len(paths) or not files:
        raise fail("INVALID_FOLDER_UPLOAD", "파일과 상대 경로 목록이 일치하지 않습니다.")
    upload_items = []
    for upload, raw_path in zip(files, paths):
        safe_path = _safe_relative_path(raw_path)
        if not _is_ignored_path(safe_path):
            upload_items.append((upload, safe_path))
    if not upload_items:
        raise fail("NO_SUPPORTED_FILES", "제외 폴더 외에 업로드할 파일이 없습니다.")
    if len(upload_items) > MAX_FOLDER_FILES:
        raise fail("TOO_MANY_FILES", "폴더 업로드는 최대 500개 파일까지 허용됩니다.", 413)

    workspace_id, root = _create_workspace(name, user.id)
    seen: set[str] = set()
    total_bytes = 0
    try:
        for upload, relative in upload_items:
            relative = _validate_file_path(relative)
            dedupe_key = relative.casefold()
            if dedupe_key in seen:
                raise fail("DUPLICATE_PATH", "대소문자만 다른 중복 경로가 포함되어 있습니다.")
            seen.add(dedupe_key)
            content = await upload.read(MAX_FILE_BYTES + 1)
            _validate_file_bytes(relative, content)
            total_bytes += len(content)
            if total_bytes > MAX_FOLDER_UPLOAD_BYTES:
                raise fail("FOLDER_TOO_LARGE", "폴더 업로드 총 용량은 100MB 이하여야 합니다.", 413)
            _write_bytes(root, relative, content)
        return {"id": workspace_id, "name": name, "file_count": len(upload_items), "total_bytes": total_bytes}
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise


@router.post("/archive", status_code=201)
async def upload_archive(file: UploadFile = File(...), user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    filename = file.filename or ""
    if Path(filename).suffix.lower() != ".zip":
        raise fail("UNSUPPORTED_ARCHIVE", "ZIP 파일만 업로드할 수 있습니다.")
    archive_bytes = await file.read(MAX_ARCHIVE_BYTES + 1)
    if not archive_bytes or len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise fail("ARCHIVE_TOO_LARGE", "ZIP 파일은 100MB 이하여야 합니다.", 413)

    try:
        archive = zipfile.ZipFile(BytesIO(archive_bytes))
        infos = archive.infolist()
    except (zipfile.BadZipFile, OSError) as exception:
        raise fail("INVALID_ARCHIVE", "ZIP 파일이 손상되었거나 올바르지 않습니다.") from exception

    if len(infos) > MAX_FILES_PER_WORKSPACE:
        raise fail("TOO_MANY_ARCHIVE_ENTRIES", "ZIP 내부 항목은 최대 2,000개까지 허용됩니다.", 413)

    entries = []
    total_uncompressed = 0
    seen: set[str] = set()
    for info in infos:
        if info.is_dir():
            directory_name = info.filename.rstrip("/")
            if directory_name:
                safe_directory = _safe_relative_path(directory_name)
                if _is_ignored_path(safe_directory):
                    continue
            continue
        if info.flag_bits & 0x1:
            raise fail("ENCRYPTED_ARCHIVE_NOT_ALLOWED", "암호화된 ZIP은 허용되지 않습니다.")
        unix_mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(unix_mode):
            raise fail("ARCHIVE_SYMLINK_NOT_ALLOWED", "ZIP 내부 심볼릭 링크는 허용되지 않습니다.")
        safe_archive_path = _safe_relative_path(info.filename)
        if _is_ignored_path(safe_archive_path):
            continue
        relative = _validate_file_path(safe_archive_path)
        dedupe_key = relative.casefold()
        if dedupe_key in seen:
            raise fail("DUPLICATE_PATH", "ZIP 안에 중복 경로가 있습니다.")
        seen.add(dedupe_key)
        if info.file_size > MAX_FILE_BYTES:
            raise fail("ARCHIVE_FILE_TOO_LARGE", "ZIP 내부 파일 하나는 50MB 이하여야 합니다.", 413)
        total_uncompressed += info.file_size
        if total_uncompressed > MAX_ARCHIVE_EXPANDED_BYTES:
            raise fail("ARCHIVE_EXPANSION_LIMIT", "ZIP 압축 해제 총 용량은 500MB 이하여야 합니다.", 413)
        if info.file_size and (info.compress_size == 0 or info.file_size / info.compress_size > MAX_ARCHIVE_RATIO):
            raise fail("ARCHIVE_RATIO_LIMIT", "압축률이 안전 기준을 초과한 ZIP입니다.", 413)
        entries.append((info, relative))

    workspace_id, root = _create_workspace(filename, user.id)
    extracted_bytes = 0
    try:
        for info, relative in entries:
            target = _safe_target(root, relative, create_parent=True)
            temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
            written = 0
            with archive.open(info, "r") as source, temporary.open("wb") as destination:
                while True:
                    block = source.read(1024 * 1024)
                    if not block:
                        break
                    written += len(block)
                    extracted_bytes += len(block)
                    if written > MAX_FILE_BYTES or extracted_bytes > MAX_ARCHIVE_EXPANDED_BYTES:
                        raise fail("ARCHIVE_EXPANSION_LIMIT", "ZIP 압축 해제 용량 제한을 초과했습니다.", 413)
                    destination.write(block)
            content = temporary.read_bytes()
            _validate_file_bytes(relative, content)
            temporary.replace(target)
        return {"id": workspace_id, "name": filename, "file_count": len(entries), "total_bytes": extracted_bytes}
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise
    finally:
        archive.close()


@router.get("")
def list_workspaces(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    workspaces = []
    for root in WORKSPACE_ROOT.iterdir():
        if not root.is_dir() or root.is_symlink():
            continue
        try:
            metadata = _metadata(root)
        except (OSError, json.JSONDecodeError):
            continue
        if metadata.get("owner_id") != user.id:
            continue
        entries = _file_entries(root)
        public_metadata = {key: value for key, value in metadata.items() if key != "owner_id"}
        workspaces.append({**public_metadata, "file_count": len(entries), "total_bytes": sum(item["size"] for item in entries)})
    workspaces.sort(key=lambda item: item["created_at"], reverse=True)
    return {"items": workspaces, "total": len(workspaces)}


@router.get("/{workspace_id}/files")
def list_workspace_files(workspace_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    root = _workspace_path(workspace_id, user.id)
    entries = _file_entries(root)
    metadata = {key: value for key, value in _metadata(root).items() if key != "owner_id"}
    return {"workspace": metadata, "items": entries, "total": len(entries)}


@router.get("/{workspace_id}/download")
def download_workspace(workspace_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> StreamingResponse:
    root = _workspace_path(workspace_id, user.id)
    archive = tempfile.SpooledTemporaryFile(max_size=10 * 1024 * 1024, mode="w+b")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        for entry in _file_entries(root):
            target = _safe_target(root, entry["path"])
            if target.is_file():
                zipped.write(target, entry["path"])
    archive.seek(0)

    def stream_archive():
        try:
            while content := archive.read(1024 * 1024):
                yield content
        finally:
            archive.close()

    return StreamingResponse(
        stream_archive(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="documind-workspace.zip"'},
    )


@router.get("/{workspace_id}/file")
def read_workspace_file(workspace_id: str, path: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    root = _workspace_path(workspace_id, user.id)
    relative = _validate_file_path(path)
    target = _safe_target(root, relative)
    if not target.is_file():
        raise fail("FILE_NOT_FOUND", "작업공간에서 파일을 찾을 수 없습니다.", 404)
    extension = _file_extension(relative)
    if extension not in IMAGE_EXTENSIONS and target.stat().st_size > MAX_EDIT_BYTES:
        raise fail("FILE_TOO_LARGE_TO_READ", "미리보기는 파일당 1MB까지 지원합니다.", 413)
    if extension in IMAGE_EXTENSIONS and target.stat().st_size > MAX_IMAGE_PREVIEW_BYTES:
        return {"path": relative, "content": "이미지는 작업공간에 보존되며 2MB 초과 이미지는 브라우저 미리보기를 생략합니다.", "sha256": sha256(target.read_bytes()).hexdigest(), "size": target.stat().st_size}
    content = target.read_bytes()
    if extension in IMAGE_EXTENSIONS:
        mime_type = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".ico": "image/x-icon"}[extension]
        data_url = f"data:{mime_type};base64,{base64.b64encode(content).decode('ascii')}"
        return {"path": relative, "content": "이미지는 작업공간에 보존되며 현재 AI 파일 분석에는 전달하지 않습니다.", "image_data_url": data_url, "sha256": sha256(content).hexdigest(), "size": len(content)}
    if extension in DOCUMENT_EXTENSIONS:
        text = extract_document_text(extension, content)
    else:
        if b"\x00" in content:
            raise fail("BINARY_CONTENT_NOT_ALLOWED", "바이너리 파일은 텍스트 미리보기를 지원하지 않습니다.")
        text = content.decode("utf-8", errors="replace")
    return {"path": relative, "content": text, "sha256": sha256(content).hexdigest(), "size": len(content)}


@router.get("/{workspace_id}/raw-file")
def download_workspace_file(workspace_id: str, path: str, user: AuthenticatedUser = Depends(get_current_user)) -> FileResponse:
    root = _workspace_path(workspace_id, user.id)
    relative = _validate_file_path(path)
    target = _safe_target(root, relative)
    if not target.is_file():
        raise fail("FILE_NOT_FOUND", "작업공간에서 파일을 찾을 수 없습니다.", 404)
    return FileResponse(target, filename=Path(relative).name, media_type="application/octet-stream")


@router.post("/{workspace_id}/assistant")
def ask_workspace(
    workspace_id: str,
    request: WorkspacePrompt,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    root = _workspace_path(workspace_id, user.id)
    files = []
    context_size = 0
    for entry in _file_entries(root):
        if len(files) >= MAX_AI_CONTEXT_FILES or context_size >= MAX_AI_CONTEXT_CHARS:
            break
        relative = entry["path"]
        extension = _file_extension(relative)
        if _is_sensitive_path(relative) or extension in IMAGE_EXTENSIONS:
            continue
        target = _safe_target(root, relative)
        try:
            if target.stat().st_size > MAX_EDIT_BYTES:
                continue
            content = target.read_bytes()
            if extension in DOCUMENT_EXTENSIONS:
                text = extract_document_text(extension, content)
            elif b"\x00" not in content:
                text = content.decode("utf-8", errors="replace")
            else:
                continue
        except Exception:
            continue
        remaining = MAX_AI_CONTEXT_CHARS - context_size
        text = text[:remaining]
        if not text.strip():
            continue
        files.append({"path": relative, "content": _redact_secrets(text), "sha256": sha256(content).hexdigest()})
        context_size += len(text)

    if not files:
        raise fail("NO_READABLE_FILES", "AI가 읽을 수 있는 텍스트 파일이 작업공간에 없습니다.", 422)
    language_instruction = (
        "Answer in Korean, even if the workspace files are written in another language."
        if re.search(r"[가-힣]", request.prompt)
        else "Answer in the same language as the user's request; use Korean if the language is unclear."
    )
    if request.mode == "analysis":
        prompt = (
            f"Read-only analysis mode. {language_instruction} Answer the user's question using the supplied files. "
            "Do not propose writes or deletes; return an empty operations array.\n\n"
            + request.prompt
        )
    else:
        prompt = (
            f"Edit mode. {language_instruction} Propose only the requested file changes; do not claim they are applied. "
            "For large files, use exact-match patch operations instead of a full-file replacement.\n\n"
            + request.prompt
        )
    try:
        plan = generate_workspace_plan(prompt, files)
    except Exception:
        raise fail("AZURE_OPENAI_UNAVAILABLE", "Azure OpenAI 호출에 실패했습니다. 설정과 권한을 확인하세요.", 502)

    answer = str(plan.get("answer", "분석을 마쳤습니다."))[:6000]
    if request.mode == "analysis":
        return {"id": None, "mode": "analysis", "answer": answer, "operations": []}

    operations = []
    seen_paths: set[str] = set()
    context_paths = {item["path"].casefold() for item in files}
    try:
        for raw_operation in plan.get("operations", [])[:20]:
            operation = ChangeOperation.model_validate(raw_operation)
            relative = _validate_file_path(operation.path)
            if _is_sensitive_path(relative) or relative.casefold() in seen_paths:
                continue
            seen_paths.add(relative.casefold())
            target = _safe_target(root, relative)
            if target.exists() and not target.is_file():
                continue
            if target.exists() and relative.casefold() not in context_paths:
                continue
            current_hash = sha256(target.read_bytes()).hexdigest() if target.is_file() else None
            current_size = target.stat().st_size if target.is_file() else 0
            operation_kind = operation.operation
            proposed_content = operation.content
            patch_count = 0
            if operation.operation == "patch":
                if current_hash is None or operation.patches is None:
                    raise ValueError("PATCH_REQUIRES_EXISTING_FILE")
                try:
                    source_text = target.read_bytes().decode("utf-8-sig")
                    proposed_content = apply_text_patches(
                        source_text,
                        [patch.model_dump() for patch in operation.patches],
                    )
                except (UnicodeDecodeError, ValueError) as exception:
                    raise ValueError("PATCH_TARGET_NOT_UNIQUE_OR_NOT_UTF8") from exception
                operation_kind = "write"
                patch_count = len(operation.patches)
            before_content = None
            if target.is_file() and current_size <= MAX_EDIT_BYTES and _file_extension(relative) in TEXT_EXTENSIONS:
                previous_bytes = target.read_bytes()
                if b"\x00" not in previous_bytes:
                    before_content = previous_bytes.decode("utf-8", errors="replace")
            if operation_kind == "delete" and current_hash is None:
                continue
            if operation_kind == "write" and proposed_content is None:
                continue
            if operation_kind == "write" and len(proposed_content.encode("utf-8")) > MAX_EDIT_BYTES:
                raise ValueError("EDIT_TOO_LARGE")
            operations.append({
                "operation": operation_kind,
                "path": relative,
                "content": proposed_content,
                "reason": operation.reason,
                "expected_sha256": current_hash,
                "expected_size": current_size,
                "proposed_size": len(proposed_content.encode("utf-8")) if operation_kind == "write" and proposed_content is not None else 0,
                "before_content": before_content,
                "patch_count": patch_count,
            })
    except Exception as exception:
        raise fail("INVALID_AI_CHANGESET", "AI가 안전한 변경안 형식으로 응답하지 않아 적용 제안을 중단했습니다.", 502) from exception

    change_id = str(uuid4())
    changeset = {
        "id": change_id,
        "workspace_id": workspace_id,
        "mode": "edit",
        "answer": answer,
        "operations": operations,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "proposed",
    }
    CHANGESETS[change_id] = changeset
    return changeset


@router.post("/{workspace_id}/changes/{change_id}/apply")
def apply_workspace_changes(
    workspace_id: str,
    change_id: str,
    request: ApplyChangesRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    if not request.confirm:
        raise fail("CONFIRMATION_REQUIRED", "변경 사항 적용 확인이 필요합니다.", 400)
    root = _workspace_path(workspace_id, user.id)
    changeset = CHANGESETS.get(change_id)
    if changeset is None or changeset["workspace_id"] != workspace_id or changeset["status"] != "proposed":
        raise fail("CHANGESET_NOT_FOUND", "적용 가능한 변경 제안을 찾을 수 없습니다.", 404)

    projected_total = sum(item["size"] for item in _file_entries(root))
    projected_count = len(_file_entries(root))
    prepared = []
    for operation in changeset["operations"]:
        target = _safe_target(root, operation["path"])
        if target.exists() and not target.is_file():
            raise fail("PATH_IS_DIRECTORY", f"파일 경로가 디렉터리입니다: {operation['path']}", 409)
        actual_hash = sha256(target.read_bytes()).hexdigest() if target.is_file() else None
        if actual_hash != operation["expected_sha256"]:
            raise fail("WORKSPACE_CHANGED", f"제안 생성 후 파일이 바뀌었습니다: {operation['path']}. 다시 분석해 주세요.", 409)
        if operation["operation"] == "write":
            content = operation["content"].encode("utf-8")
            if len(content) > MAX_EDIT_BYTES:
                raise fail("EDIT_TOO_LARGE", "AI가 제안하는 파일 수정은 UTF-8 기준 1MB까지 허용됩니다.", 413)
            _validate_file_bytes(operation["path"], content)
            if operation["expected_sha256"] is None:
                projected_count += 1
            if projected_count > MAX_FILES_PER_WORKSPACE:
                raise fail("WORKSPACE_FILE_LIMIT", "작업공간에는 최대 2,000개 파일까지 허용됩니다.", 413)
            projected_total += len(content) - operation["expected_size"]
            if projected_total > MAX_WORKSPACE_BYTES:
                raise fail("WORKSPACE_SIZE_LIMIT", "작업공간 용량은 500MB를 초과할 수 없습니다.", 413)
            prepared.append((operation, content))
        else:
            projected_total -= operation["expected_size"]
            projected_count -= 1
            prepared.append((operation, None))

    for operation, content in prepared:
        target = _safe_target(root, operation["path"], create_parent=operation["operation"] == "write")
        if operation["operation"] == "write":
            _write_bytes(root, operation["path"], content)
        else:
            target.unlink()
            parent = target.parent
            while parent != root and parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent

    _audit(root, {
        "change_id": change_id,
        "operations": [{"operation": item["operation"], "path": item["path"]} for item in changeset["operations"]],
    })
    changeset["status"] = "applied"
    return {"id": change_id, "status": "applied", "operation_count": len(changeset["operations"])}


@router.delete("/{workspace_id}")
def delete_workspace(
    workspace_id: str,
    request: DeleteWorkspaceRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    if not request.confirm:
        raise fail("CONFIRMATION_REQUIRED", "작업공간 전체 삭제 확인이 필요합니다.", 400)
    root = _workspace_path(workspace_id, user.id)
    shutil.rmtree(root)
    return {"id": workspace_id, "status": "deleted"}
