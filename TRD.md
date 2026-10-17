# DocuMind TRD

> DocuMind 제품 요구사항을 구현하기 위한 기술 설계 문서

---

## 1. 시스템 구성

```text
Browser
  |
  v
Static HTML/CSS/JavaScript Web -----> FastAPI API
                           |
             +-------------+-------------+
             |             |             |
             v             v             v
        PostgreSQL     File Storage   AI Provider
        + pgvector     (local/Blob)   (embedding/chat/VLM)
```

### 기술 스택

| 영역 | 기술 | 역할 |
|---|---|---|
| Frontend | Static HTML, CSS, JavaScript | 화면과 API 연동 |
| Backend | FastAPI, Python | 인증, 문서, 질문 API |
| Database | PostgreSQL | 계정, 문서, 기록 저장 |
| Vector Search | pgvector | 임베딩 검색 |
| Storage | 로컬 storage/Azure Blob | 원본 파일 보관 |
| AI | Azure OpenAI `gpt-4.1-mini-gs` | 근거 기반 답변 |
| Test | Pytest, Playwright | API와 사용자 흐름 검증 |
| Local | Docker Compose | 개발 환경 통일 |

### 계정 및 세션

| Method | Endpoint | 기능 |
|---|---|---|
| `POST` | `/api/auth/register` | 이메일/비밀번호 계정 생성 후 세션 발급 |
| `POST` | `/api/auth/login` | 비밀번호 확인 후 세션 발급 |
| `GET` | `/api/auth/me` | 현재 세션 계정 확인 |
| `POST` | `/api/auth/logout` | 현재 세션 폐기 및 쿠키 제거 |

- 로컬 계정 DB는 `backend/storage/documind.sqlite3`이며 소스 관리에서 제외한다.
- 이메일은 앞뒤 공백 제거 후 소문자 정규화하고 unique 제약을 적용한다. 비밀번호는 12~128자이며 PBKDF2-HMAC-SHA256 600,000회로 해시한다.
- 세션은 256-bit 난수 토큰을 사용하며 DB에는 SHA-256 토큰 해시만 저장한다. 세션은 7일 후 만료한다.
- 브라우저에는 `HttpOnly`, `SameSite=Lax` 쿠키로 전달하며 HTTPS에서는 `Secure`를 설정한다. 변경 요청은 허용된 로컬 Origin만 받는다.
- 문서/질문 라우트는 세션 사용자 ID로 필터링하고, 작업공간 메타데이터에도 소유자 ID를 기록해 읽기/수정/삭제를 검사한다.
- 첫 가입 계정은 기존 소유자 없는 작업공간을 인계받는다. 문서와 질문 메타데이터는 아직 메모리에 있어 API 재시작 시 초기화되며, 계정과 작업공간 파일은 유지된다.

정적 HTML 웹은 `web/index.html`, `web/styles.css`, `web/app.js`로 구성한다. 별도 빌드 단계 없이 Python의 `http.server` 또는 정적 호스팅에 배포할 수 있다.

### 현재 로컬 구현과 교체 지점

- `DOCUMENTS`, `CONVERSATIONS` 딕셔너리: 로컬 검증용 메모리 저장소
- `split_text`: 임시 토큰 기반 청크 분할기
- `ask_question`: 키워드 우선 검색과 무일치 시 Azure OpenAI 의미 후보 선택
- `process_document`: 등록된 문서 파서 호출, 형식별 출처 보존, 처리 상태 관리

### LLM 연결

`backend/app/ai.py`는 Azure OpenAI만 사용한다. 로컬 시작 스크립트가 Azure CLI에서 API 키를 조회해 백엔드 프로세스에만 주입한다. 키는 `.env` 및 로그에 저장하지 않는다. 외부 호출에 실패하면 검색된 근거 발췌 답변으로 폴백한다.

필수 환경변수:

```env
AZURE_OPENAI_ENDPOINT=https://lpsaoai6683krc01.openai.azure.com/
AZURE_OPENAI_API_KEY=(start.ps1가 프로세스 환경에만 주입)
AZURE_OPENAI_API_VERSION=2024-10-21
AZURE_OPENAI_CHAT_DEPLOYMENT=gpt-4.1-mini-gs
```

LLM 프롬프트는 검색된 청크만 컨텍스트로 전달하고, 근거가 부족하면 답변하지 않도록 제한한다. API 키는 소스 코드와 프론트엔드에 포함하지 않는다.

운영 전환 시 메모리 저장소를 PostgreSQL 모델로 교체하고, `ask_question`의 키워드 검색을 임베딩 생성 및 pgvector 검색으로 교체한다. 이후 선택된 청크를 LLM에 전달해 자연어 답변을 생성한다.

### HTML 실행 구성

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

`start.ps1`은 Azure CLI 로그인 확인, 리소스 키 조회, 백엔드와 정적 웹의 독립 프로세스 시작, `%TEMP%\documind`에 로그/PID 저장을 수행한다. 터미널 종료 후에도 서버가 유지된다. `stop.ps1`은 기록된 프로세스만 종료한다.

- HTML 웹 주소: `http://127.0.0.1:5500`
- API 주소: `http://127.0.0.1:8000`
- HTML 웹은 `multipart/form-data`로 API를 호출한다.
- API는 `localhost`와 `127.0.0.1`의 3000/5500 포트를 CORS 허용한다.

### 작업공간 API

| Method | Endpoint | 기능 |
|---|---|---|
| `POST` | `/api/workspaces` | 폴더 파일과 상대 경로 목록을 작업공간으로 업로드 |
| `POST` | `/api/workspaces/archive` | ZIP 안전 검사 후 작업공간으로 추출 |
| `GET` | `/api/workspaces` | 저장된 작업공간 목록 |
| `GET` | `/api/workspaces/{id}/files` | 작업공간 파일 목록 |
| `GET` | `/api/workspaces/{id}/file?path=...` | 텍스트/PDF 읽기 또는 작은 이미지 미리보기 |
| `POST` | `/api/workspaces/{id}/assistant` | Azure OpenAI 분석과 변경안 생성 |
| `POST` | `/api/workspaces/{id}/changes/{changeId}/apply` | `{"confirm":true}` 승인으로 변경 적용 |
| `DELETE` | `/api/workspaces/{id}` | JSON `{ "confirm": true }` 확인 후 작업공간 전체 삭제 |

### 단일 문서 수정 API

| Method | Endpoint | 기능 |
|---|---|---|
| `POST` | `/api/documents/{id}/assistant` | Azure OpenAI 단일 파일 수정안 생성 |
| `POST` | `/api/documents/{id}/changes/{changeId}/apply` | `{"confirm":true}` 승인 후 원본 수정 또는 Markdown 수정본 생성 |

- UTF-8 텍스트 형식은 업로드 원본을 수정한다. PDF/Office/EPUB/RTF는 파싱한 텍스트를 `.md` 수정본으로 만들고 업로드 원본을 유지한다.
- 원본 파일당 AI 입력은 60,000자, 생성 파일은 512KB까지다.
- 적용 API는 제안 생성 시 SHA-256과 현재 원본을 비교한다. 불일치 시 `409 DOCUMENT_CHANGED`로 거부한다.
- 변경안을 만들 때는 파일에 쓰지 않는다. 승인 후 형식 검증과 재파싱에 성공해야 저장한다.
- Markdown 수정본은 새로운 `DocumentRecord`로 등록되어 이후 검색/질문에 사용할 수 있다.

### 작업공간 경계와 용량

- 저장 루트는 `backend/workspaces/{workspace_uuid}`다. API에서 시스템 임의 경로를 입력받지 않는다.
- 모든 상대 경로에서 절대경로, 드라이브 문자, `..`, 심볼릭 링크, Windows 예약 파일명을 차단한다.
- 지원 텍스트/코드 확장자 및 PDF와 검증된 PNG/JPG/JPEG/GIF/WEBP/ICO만 저장한다.
- EXE/DLL/SYS/BAT/CMD/PSM1/APK/DEB/ISO/JAR 등은 차단하며 파일을 실행하지 않는다.
- 파일당 50MB, 작업공간 파일 2,000개/총 500MB를 상한으로 둔다.
- 브라우저 폴더 업로드는 파일 500개/총 100MB, ZIP은 압축 상태 100MB/항목 2,000개/압축 해제 500MB/파일당 50MB다.
- ZIP 암호화, 심볼릭 링크, 경로 탈출, 압축률 100:1 초과는 거부한다.
- 일반 Office/ODF/EPUB 컨테이너는 압축 해제하지 않고 내부 경로/항목/크기/압축률을 검사한 뒤 메모리 파싱한다.
- OOXML 안의 VBA, OLE 임베딩, ActiveX, 외부 링크가 발견되면 파싱을 거부한다.
- PDF 최대 500페이지, PPTX 최대 500슬라이드, 스프레드시트 최대 100시트/100,000셀이다.
- XLSX 수식은 실행하지 않고 저장된 셀 결과값만 읽는다. 레거시 `.doc`/`.ppt`는 미지원이다.
- `.git`, `node_modules`, `.next`, `dist`, `build`, virtualenv, 캐시 디렉터리는 업로드에서 제외한다.
- Azure OpenAI 컨텍스트는 읽기 가능한 파일 최대 80개/80,000자다. 각 파일은 512KB 이하만 포함한다.
- `.env*`, credentials/secrets 경로, PEM/인증서/개인키 파일은 모델 컨텍스트에서 제외한다. 일반 텍스트 안의 API key/password/token/secret 값도 정규식으로 마스킹한다.
- 이미지 파일은 격리 저장하며 2MB 이하일 때만 웹 미리보기를 제공한다. 현재 이미지는 모델 컨텍스트로 보내지 않는다.

### AI 변경 승인 프로토콜

1. API는 작업공간 안의 허용 텍스트와 추출 가능한 PDF, 또는 선택된 단일 문서의 텍스트를 컨텍스트로 읽는다.
2. Azure OpenAI는 `answer`와 최대 20개 `write`/`delete` 작업을 JSON으로 반환한다. 프롬프트 인젝션을 포함한 파일 내용은 신뢰하지 않는 데이터로 취급한다.
3. 서버는 경로, 확장자, 내용 크기, 중복 경로를 다시 검증하고 변경안을 `proposed` 상태로 반환한다.
4. UI는 변경 전/후 텍스트와 사유를 보여주고 적용 확인을 받는다.
5. 적용 API는 모든 작업의 원본 SHA-256과 작업공간 용량/파일 개수를 먼저 확인한다. 한 항목이라도 충돌하면 전체 적용을 거부한다.
6. 승인된 작업만 작업공간 내부에 원자적 파일 교체/삭제로 반영하고 내용 없이 경로·작업 종류·시각을 audit JSONL에 기록한다.

변경안 상태는 메모리에 있으므로 API 재시작 후 미적용 제안은 만료된다. 업로드 작업공간 파일은 디스크에 남아 재조회할 수 있다.

## 2. 모듈 책임

| 모듈 | 책임 |
|---|---|
| `web` | 로그인, 업로드, 문서 목록, 질문 화면 |
| `api` | 인증, 문서 CRUD, 질문, 기록, 피드백 |
| `ingestion` | 파일 검증, 텍스트 추출, 청크 생성 (임베딩은 후속 단계) |
| `retrieval` | 사용자 범위 필터링, 키워드 검색, 무일치 시 Azure OpenAI 의미 후보 선택 (pgvector는 후속 단계) |
| `generation` | 컨텍스트 구성, 답변, 출처 매핑, 거절 처리 |
| `persistence` | ORM 모델, 마이그레이션, 인덱스 |
| `observability` | request ID, 로그, 처리 시간, 실패율 |

## 3. 파일 업로드 기술 설계

### 3.1 업로드 요청

```http
POST /api/documents
Authorization: Bearer <access-token>
Content-Type: multipart/form-data
```

요청 필드:

```text
file: handbook.pdf
```

성공 응답:

```json
{
  "id": "document-uuid",
  "filename": "handbook.pdf",
  "file_type": "pdf",
  "file_size": 1048576,
  "status": "uploaded",
  "created_at": "2026-10-10T12:00:00Z"
}
```

업로드 응답의 `uploaded`는 분석 완료를 의미하지 않는다. 프론트엔드는 상태 API를 호출해 `ready` 여부를 확인한다.

### 3.2 검증 순서

1. JWT에서 `user_id`를 확인한다.
2. 파일이 정확히 1개인지 확인한다.
3. 크기가 0보다 크고 제한 이하인지 확인한다.
4. 파일명 길이와 확장자를 확인한다.
5. MIME 타입과 파일 시그니처를 확인한다.
6. SHA-256으로 중복 여부를 확인한다.
7. 문서 ID를 생성하고 임시 파일로 저장한다.
8. 데이터베이스에 `uploaded` 레코드를 생성한다.
9. 원본 파일을 확정 저장소로 이동한다.
10. 문서 처리 작업을 시작한다.

검증 실패 시 원본 파일을 확정 저장하지 않는다.

### 3.3 저장 경로

사용자가 입력한 파일명을 경로에 직접 사용하지 않는다.

```text
storage/{user_id}/{document_id}/original.{validated_extension}
```

표시용 이름은 `documents.filename`에 저장한다. 삭제 시 원본, 추출 데이터, 청크, 임베딩을 모두 삭제한다.

### 3.4 파일별 처리

| 형식 | 처리 방법 | 출처 |
|---|---|---|
| PDF | 페이지별 텍스트 추출, 최대 500페이지 | 문서명 + 페이지 |
| MD/TXT/RST | UTF-8 텍스트, Markdown 구조 유지 | 문서명 + 청크 |
| CSV/TSV | CSV reader로 행/열을 구분해 텍스트화 | 문서명 + 행 청크 |
| JSON/JSONL | JSON 파싱 후 Unicode 유지 직렬화 | 문서명 + 청크 |
| YAML/YML | `safe_load`만 사용, 임의 객체 생성 금지 | 문서명 + 청크 |
| TOML/XML | TOML 파서 및 defused XML parser | 문서명 + 청크 |
| HTML/HTM | script/style/noscript/template 노드 제거 후 본문 추출 | 문서명 + 청크 |
| RTF | RTF 마크업 제거 | 문서명 + 청크 |
| DOCX | 문단과 표 행 추출 | 문서명 + 문단/표 행 |
| PPTX | 슬라이드별 텍스트와 표 셀, 최대 500장 | 문서명 + 슬라이드 |
| XLSX/XLS | 시트/셀 값을 읽고 수식은 실행하지 않음, 최대 100,000셀 | 문서명 + 시트/행 |
| ODT/ODS/ODP | OpenDocument 본문/시트/프레젠테이션 텍스트 | 문서명 + 섹션 |
| EPUB | XHTML/HTML 챕터 텍스트 추출 | 문서명 + 챕터 |
| 이미지 에셋 | 작업공간 저장, 2MB 이하 미리보기; VLM/OCR 미수행 | 파일명 + 이미지 ID |
| 영상 | 향후 키프레임/VLM + ASR + 자막 | 파일명 + 시간 구간 |

ZIP 기반 Office/ODF/EPUB 파일은 압축 해제하지 않고 컨테이너 항목, 내부 경로, 심볼릭 링크, 총 압축 해제 크기 250MB, 항목 3,000개, 압축률 200:1 한도를 검사한 뒤 라이브러리에서 메모리 파싱한다. `.doc`/`.ppt` 레거시 OLE 형식은 미지원이다.

### 3.5 오류 코드

| HTTP | 코드 | 의미 |
|---:|---|---|
| 400 | `FILE_REQUIRED` | 파일이 없거나 여러 개 전달됨 |
| 400 | `UNSUPPORTED_FILE_TYPE` | 허용하지 않은 형식 |
| 400 | `INVALID_FILE_SIGNATURE` | 확장자와 실제 형식 불일치 |
| 400 | `EMPTY_DOCUMENT` | 파일이 비어 있거나 텍스트가 없음 |
| 413 | `FILE_TOO_LARGE` | 크기 제한 초과 |
| 409 | `DUPLICATE_DOCUMENT` | 동일 파일이 이미 존재함 |
| 422 | `FILE_PARSE_FAILED` | 파서가 파일을 읽지 못함 |
| 422 | `SCAN_PDF_NOT_SUPPORTED` | OCR 미지원 스캔 PDF |
| 422 | `ENCRYPTED_FILE_NOT_SUPPORTED` | 암호화 파일 |

## 4. 문서 처리 파이프라인

```text
파일 업로드
  -> 확장자/MIME/시그니처 검증
  -> 원본 저장
  -> uploaded
  -> 텍스트 또는 미디어 추출
  -> processing
  -> 청크 분할
  -> 임베딩 생성
  -> document_chunks 저장
  -> ready
```

### 상태

| 상태 | 의미 |
|---|---|
| `uploaded` | 파일 저장 완료, 분석 대기 |
| `processing` | 추출/청크/임베딩 작업 중 |
| `ready` | 검색과 질문 가능 |
| `failed` | 오류 코드와 재시도 가능 |

### 상태 조회

```http
GET /api/documents/{document_id}/status
Authorization: Bearer <access-token>
```

프론트엔드는 2초 간격으로 최대 30회 폴링한다. 60초 동안 상태 변경이 없으면 폴링을 중지한다.

## 5. 멀티모달 파이프라인

### 이미지

1. 이미지 MIME과 시그니처를 검증한다.
2. 이미지 크기와 해상도를 제한한다.
3. VLM에 이미지를 전달한다.
4. 설명, OCR 텍스트, 표/객체 정보를 구조화한다.
5. 결과와 원본 이미지 ID를 함께 저장한다.
6. 결과 텍스트를 임베딩해 검색한다.

### 영상

1. 컨테이너와 코덱을 확인한다.
2. 장면 전환 또는 10초 간격으로 키프레임을 생성한다.
3. 음성을 ASR로 변환한다.
4. 기존 자막을 추출한다.
5. 키프레임을 VLM으로 요약한다.
6. 음성, 자막, 프레임 설명을 시간 구간별로 합친다.
7. 구간별 임베딩을 저장한다.
8. 답변 출처에 시작/종료 시간을 포함한다.

영상 전체를 VLM에 한 번에 전송하지 않으며, 영상 파일은 최대 200MB·5분으로 제한한다.

## 6. 검색과 답변

1. 현재 로컬 사용자 소유이며 `ready`인 문서 청크만 대상으로 한다.
2. 질문/청크의 한글·영문 토큰 교집합으로 키워드 후보를 점수화한다.
3. 키워드 후보가 있으면 상위 5개를 Azure OpenAI에 제공한다.
4. 키워드 후보가 0개면 최근 청크 최대 60개를 bounded semantic fallback 후보로 제공한다.
5. Azure OpenAI는 JSON의 `source_ids`로 제공된 후보 중 근거가 되는 출처만 선택한다.
6. 반환 ID를 서버 후보 ID와 교차 검증하고, 일치하는 source가 있을 때만 `grounded=true`로 저장한다.
7. 모델이 출처를 고르지 않으면 답변 텍스트를 신뢰하지 않고 근거 부족 응답을 반환한다.
8. Azure 호출 실패 시 키워드 후보가 있을 때만 근거 발췌 방식으로 fallback한다. 키워드/AI 출처가 모두 없으면 출처 0개다.

### 검색 기준

- 청크 크기: 500~800 토큰
- 청크 중첩: 현재 없음
- 키워드 후보 기본 결과 수: 5개
- 의미 fallback 최대 후보: 60개, 정렬된 최신 문서/청크 우선
- Azure OpenAI에 전달하는 청크 발췌: 후보별 최대 900자
- 벡터 유사도 임계값: 미구현, pgvector 도입 시 별도 설정
- 일반 검색 P95 목표: 2초 이하
- AI 답변 P95 목표: 10초 이하

### 답변 규칙

- 검색된 콘텐츠에 있는 내용만 사용한다.
- 근거가 부족하면 답변을 생성하지 않는다.
- 답변에는 최소 1개의 출처를 포함한다.
- 출처 위치는 PDF 페이지, 슬라이드, 시트/범위, 이미지 ID 또는 영상 시간이다.

## 7. 데이터 모델

### User

- `id`
- `email`
- `password_hash`
- `created_at`

### Document

- `id`
- `user_id`
- `filename`
- `storage_path`
- `file_type`
- `file_size`
- `sha256`
- `status`
- `error_code`
- `error_message`
- `created_at`
- `processed_at`

### DocumentChunk

- `id`
- `document_id`
- `content`
- `page_number`
- `section_name`
- `start_time`
- `end_time`
- `chunk_index`
- `embedding`

### Conversation

- `id`
- `user_id`
- `question`
- `answer`
- `retrieved_chunks`
- `created_at`

### Feedback

- `id`
- `conversation_id`
- `rating`
- `comment`
- `created_at`

## 8. API 설계

| Method | Endpoint | 설명 |
|---|---|---|
| `POST` | `/api/auth/signup` | 회원가입 |
| `POST` | `/api/auth/login` | 로그인 |
| `POST` | `/api/documents` | 문서 업로드 |
| `GET` | `/api/documents` | 문서 목록 |
| `GET` | `/api/documents/{id}` | 문서 상세 |
| `GET` | `/api/documents/{id}/status` | 처리 상태 |
| `DELETE` | `/api/documents/{id}` | 문서 삭제 |
| `POST` | `/api/documents/{id}/retry` | 처리 재시도 |
| `POST` | `/api/questions` | 질문/답변 생성 |
| `GET` | `/api/conversations` | 질문 기록 조회 |
| `DELETE` | `/api/conversations/{id}` | 질문 기록 삭제 |
| `POST` | `/api/conversations/{id}/feedback` | 답변 평가 |
| `GET` | `/api/health` | 서버 상태 |

공통 규칙:

- 보호 API는 `Authorization: Bearer <token>`을 요구한다.
- 성공 응답은 JSON이다.
- 오류 형식은 `{ "code": "ERROR_CODE", "message": "..." }`다.
- 목록 기본값은 `page=1`, `size=20`이다.
- 질문 최대 길이는 1,000자다.
- 소유하지 않은 리소스는 `404`로 응답한다.

## 9. 보안과 운영

### 보안

- 비밀번호는 Argon2 또는 bcrypt로 해시한다.
- 파일명은 저장 경로에 직접 사용하지 않는다.
- MIME, 확장자, 시그니처를 모두 검증한다.
- 모든 문서/청크 조회에 `user_id` 조건을 포함한다.
- JWT 키와 AI API 키는 환경변수로 주입한다.
- HTML은 프론트엔드에서 이스케이프한다.
- 파일을 실행하거나 ISO를 마운트하지 않는다.

### 장애 처리

- 외부 AI 호출 타임아웃: 30초
- AI 호출 자동 재시도: 최대 1회
- 문서 처리 실패 시 원본은 보존하고 재시도 가능
- 사용자에게 스택 트레이스와 키를 노출하지 않음

### 관측성

- 모든 요청에 `request_id`를 부여한다.
- 처리 실패율, 질문 응답 시간, AI 실패율을 기록한다.
- 운영 환경에서는 Application Insights 또는 동등한 도구로 로그를 전송한다.

## 10. 환경변수

```env
DATABASE_URL=
JWT_SECRET_KEY=
AZURE_OPENAI_ENDPOINT=https://lpsaoai6683krc01.openai.azure.com/
AZURE_OPENAI_API_KEY=(start.ps1가 프로세스에만 주입)
AZURE_OPENAI_API_VERSION=2024-10-21
AZURE_OPENAI_CHAT_DEPLOYMENT=gpt-4.1-mini-gs
STORAGE_ROOT=./storage
MAX_UPLOAD_SIZE_MB=50
VECTOR_SCORE_THRESHOLD=0.70
```

폴더 작업공간 한도는 `workspaces.py`의 상수로 관리한다: 폴더 100MB/500파일, ZIP 100MB/2,000항목, 압축 해제 500MB, 작업공간 총 500MB, AI 입력 80파일/80,000자, 변경 제안 최대 20개/파일당 512KB.

## 11. 테스트 기준

문서 파서 회귀 테스트는 `backend/tests/test_parsers.py`에서 실행하며, 개발 의존성은 `backend/requirements-dev.txt`에 둔다.

### 기능

- PDF가 `uploaded -> ready`로 전환되는가?
- Markdown의 제목과 문단이 검색되는가?
- PDF, MD, TXT, CSV/TSV, JSON/JSONL, YAML, TOML, XML, HTML, RTF, DOCX, PPTX, XLSX/XLS, ODT/ODS/ODP, EPUB이 텍스트와 위치를 추출하는가?
- 확장자만 바꾼 파일이 거부되는가?
- 50MB 초과, 0바이트, 중복 파일이 거부되는가?
- 실행 파일, ISO, RAW가 차단되는가?
- 다른 사용자의 문서와 상태를 조회할 수 없는가?
- 폴더 업로드가 상대경로를 유지하고 `.git`, `node_modules`, `.env`를 제외하는가?
- ZIP의 `../` 경로, 심볼릭 링크, 암호화 항목, 압축률/용량 초과를 거부하는가?
- 작업공간 파일 읽기가 루트 밖 경로와 심볼릭 링크를 차단하는가?
- AI 제안은 사용자가 확인하기 전 파일을 수정/삭제하지 않는가?
- 제안 후 파일이 바뀌면 SHA-256 충돌로 전체 적용을 거부하는가?
- 비밀 파일/토큰이 Azure OpenAI 컨텍스트에서 제외 또는 마스킹되는가?
- 삭제/쓰기 이후 audit에 내용이 아닌 경로와 작업 종류만 기록되는가?
- 답변 출처 위치가 실제 문서와 일치하는가?
- 영상 출처 시간이 실제 구간과 일치하는가?
- 근거 없는 질문에 추측으로 답하지 않는가?

### 성능

| 항목 | 목표 |
|---|---:|
| 문서 목록 응답 | 500ms 이하 |
| 일반 검색 P95 | 2초 이하 |
| AI 답변 P95 | 10초 이하 |
| 10MB PDF 처리 | 60초 이하 |
| 이미지 1장 처리 | 15초 이하 |
| 동시 질문 처리 | 5건 이상 |

## 12. 개발 순서

1. Next.js/FastAPI 프로젝트와 Docker Compose 구성
2. 현재 MVP는 메모리 저장소로 동작하며, 운영 전환 시 PostgreSQL/pgvector 연결
3. 인증과 사용자 격리 구현
4. PDF/Office/텍스트 문서 업로드 및 파서 처리
5. 키워드 검색과 Azure OpenAI 의미 fallback 구현; pgvector 검색은 후속 단계
6. AI 답변과 출처 연결
7. 질문 기록과 피드백 구현
8. API/Playwright 테스트 작성
9. 이미지 VLM 파이프라인 추가
10. 영상 키프레임/ASR 파이프라인 추가
11. 배포와 성능 측정
