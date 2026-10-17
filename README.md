# DocuMind

> 업로드한 문서를 검색하고, 근거와 함께 답변받는 AI 지식관리 서비스

---

## 빠른 요약

| 항목 | 내용 |
|---|---|
| 해결 문제 | 문서/코드 폴더를 읽고 분석하며 근거를 확인하기 어려움 |
| 문서 형식 | PDF, Markdown, TXT, CSV/TSV, JSON/YAML/TOML/XML, HTML/RTF, DOCX/PPTX/XLSX/XLS, ODT/ODS/ODP, EPUB |
| 작업공간 | 문서 질문과 근거 확인, 개별 파일 AI 수정, 폴더/ZIP 작업공간 편집 |
| 계정 | 이메일/비밀번호 가입, 로그인 세션, 계정별 문서와 작업공간 분리 |
| 핵심 기능 | 문서 처리, Azure OpenAI 질문, 출처 표시, 검토·승인 기반 파일 수정 |
| 처리 흐름 | 업로드 -> 검증/파싱 -> 청크 -> 키워드/AI 의미 검색 -> 출처 답변 |
| 기술 스택 | HTML/CSS/JavaScript, FastAPI, Azure OpenAI |
| 파일 제한 | 일반 문서 50MB, 폴더 100MB, ZIP 압축 해제 500MB |
| 확장 계획 | 이미지 VLM 2차, 영상 VLM+ASR 3차 |

```text
로그인 -> 파일 업로드 -> 처리 완료 -> 질문 -> 답변과 출처 확인
```

---

## 문서

| 문서 | 담당 내용 |
|---|---|
| [PRD.md](PRD.md) | 제품 목표, 사용자, 기능 요구사항, 파일 지원 정책, 성공 지표 |
| [TRD.md](TRD.md) | 시스템 구조, 업로드 파이프라인, 데이터 모델, API, 보안, 테스트 |

---

## 제품 동작

### 1. 파일 업로드

브라우저가 `POST /api/documents`로 파일 하나를 `multipart/form-data`로 전송한다.

MVP 문서 업로드는 PDF, 텍스트/데이터 파일, Office 및 OpenDocument/EPUB 문서를 허용한다. 작업공간에서는 이미지와 ZIP도 별도 안전 정책으로 받는다.

- 최대 크기: 50MB
- 사용자별 최대 문서: 50개
- MIME 타입과 파일 시그니처 검증
- 동일 SHA-256 파일 중복 차단
- 원본 파일명은 저장 경로에 사용하지 않음

### 2. 문서 처리

```text
uploaded -> processing -> ready
										\-> failed
```

- PDF: 페이지 번호별 텍스트 추출, 최대 500페이지
- Markdown/TXT: UTF-8 본문 추출
- CSV/TSV: 행·열 데이터 텍스트화
- JSON/JSONL/YAML/TOML/XML: 안전 파싱 후 구조/값 추출
- HTML: script/style을 제거하고 본문 텍스트 추출
- RTF/DOCX: 문단 추출, DOCX 표 행 포함
- ODT/ODP: 문서 본문 텍스트 추출
- PPTX: 슬라이드별 텍스트, 최대 500장
- XLSX/XLS/ODS: 시트·셀 값 추출, 수식 실행 금지
- EPUB: 챕터 HTML 텍스트 추출
- 처리 완료 문서만 검색과 질문에 사용
- 실패 시 오류 코드와 재시도 기능 제공

### 3. 개별 문서 수정

문서 목록의 `AI 수정`에서 변경을 요청하고, 변경 전/후를 검토한 다음 `수정 승인 및 적용`을 눌러 반영한다.

- TXT, Markdown, CSV, JSON, YAML 등 UTF-8 텍스트 문서는 승인 후 업로드 원본을 수정한다.
- PDF, Office, EPUB, RTF 등 구조화 형식은 원본을 보존하고 추출 텍스트 기반 Markdown 수정본을 새 문서로 만든다.
- 수정 제안은 문서당 512KB, AI 입력은 추출 텍스트 60,000자까지 허용한다.
- 수정 제안 생성 후 원본 해시가 바뀌면 적용을 거부하고 다시 제안하도록 한다.
- Office 파일의 레이아웃/서식 보존 편집은 지원하지 않는다.

### 4. 질문과 답변

STEP 02의 `질문 / 수정 요청` 전환을 사용한다. 질문 모드는 출처가 포함된 답변을 만들고, 수정 요청 모드는 업로드 문서를 선택해 변경안과 전/후 비교를 표시한다. 수정은 사용자가 승인해야 적용된다.

1. 처리 완료된 사용자의 청크를 키워드로 우선 찾는다.
2. 키워드가 하나도 겹치지 않으면 최근 청크 최대 60개를 제한된 후보로 Azure OpenAI에 전달한다.
3. Azure OpenAI가 질문과 실제 의미상 관련 있는 청크 ID만 선택한다.
4. 선택된 출처가 있을 때만 grounded 답변으로 표시한다.
5. 출처가 선택되지 않으면 근거 부족 메시지를 반환한다.

답변 출처는 파일 형식에 따라 다음처럼 표시한다.

- PDF: 문서명 + 페이지 번호
- Markdown: 문서명 + 청크 위치
- 이미지: 파일명 + 이미지 ID
- 영상: 파일명 + 시간 구간

---

## 파일 지원 로드맵

| 단계 | 지원 형식 | 처리 방식 |
|---|---|---|
| MVP 문서 파싱 | PDF, MD, TXT, CSV/TSV, JSON/JSONL, YAML/YML, TOML, XML, HTML, RTF, DOCX, PPTX, XLSX/XLS, ODT/ODS/ODP, EPUB | 형식별 텍스트 추출과 구조적 출처 |
| MVP 작업공간 에셋 | PNG/JPG/JPEG/GIF/WEBP/ICO, ZIP | 이미지 안전 보관/작은 미리보기, ZIP 격리 추출 |
| 2차 | 이미지 OCR/VLM, 스캔 PDF OCR | 시각 콘텐츠 검색 |
| 3차 | MP4, MOV, WEBM | 키프레임 + ASR + 자막 + VLM |
| 차단 | EXE, DLL, SYS, BAT, CMD, APK, DEB, ISO, JAR, RAW | 실행/마운트하지 않음 |

레거시 `.doc`/`.ppt`는 MVP 미지원이다. Office 프로그램 자동화에 의존하지 않는 안전한 파서를 검증한 뒤 추가한다. ZIP 기반 문서는 압축을 풀어 디스크에 쓰지 않고 컨테이너 검증 후 파싱하며, 매크로/VBA·OLE 임베딩·ActiveX·외부 링크가 있으면 거부한다.

실행 파일, 시스템 파일, 디스크 이미지는 일반 문서 검색에 바로 넣지 않는다. 파일을 실행하거나 ISO를 마운트하지 않고, 필요한 경우 별도의 격리된 정적 분석 서비스로 분리한다.

---

## 기술 구성

```text
Browser
	|
	+--> Static HTML/CSS/JavaScript Web
	|          |
	+----------+----> FastAPI API
												 |
						 +-------------+-------------+
						 |             |             |
						 v             v             v
				PostgreSQL     File Storage   AI Provider
				+ pgvector     (local/Blob)   (embedding/chat/VLM)
```

| 영역 | 기술 |
|---|---|
| Frontend | Static HTML, CSS, JavaScript |
| Backend | FastAPI, Python |
| Database | PostgreSQL + pgvector |
| Storage | 로컬 `storage/`, 운영 Azure Blob Storage |
| AI | Azure OpenAI (`gpt-4.1-mini-gs`) |
| Test | Pytest, Playwright |
| Local | Docker Compose |

### 현재 구현 상태

- 이메일/비밀번호 계정과 7일 세션을 제공한다. 비밀번호는 PBKDF2-HMAC-SHA256으로 해시하고, 세션 토큰은 HttpOnly 쿠키로 전달한다.
- 문서·질문 기록·작업공간 API는 로그인 사용자 소유 데이터만 반환한다.
- 24개 문서 확장자 업로드/삭제, 형식별 텍스트 추출과 Azure OpenAI 답변이 동작한다.
- 업로드한 단일 텍스트 문서는 원본 수정, PDF/Office 등은 Markdown 수정본 생성을 지원하며 모두 사용자 승인 후 반영한다.
- 폴더/ZIP 작업공간은 파일 목록과 미리보기를 제공하고, Azure OpenAI가 쓰기/삭제 변경안을 제안한다. 실제 반영은 승인 후 수행한다.
- 계정은 `backend/storage/documind.sqlite3`에 유지된다. 문서/질문 메타데이터는 현재 로컬 메모리 저장소라 API 재시작 시 초기화되며, 작업공간 파일은 디스크에 남고 계정 소유권 메타데이터를 유지한다.
- 검색은 키워드 우선, 무일치 시 Azure OpenAI 의미 기반 후보 선택으로 동작한다. PostgreSQL/pgvector 임베딩 검색은 아직 연결 전이다.

### AI 연결

실행 스크립트가 Azure CLI 로그인 정보를 사용해 Azure OpenAI 키를 메모리에서 가져온다. 키는 `.env`나 로그 파일에 기록하지 않는다.

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

사전 조건은 `az login` 완료와 `Cognitive Services OpenAI User` 역할이다. 현재 연결 대상은 `lpsaoai6683krc01`의 `gpt-4.1-mini-gs` 배포다.

### 폴더 분석과 파일 수정

작업공간 영역에서 폴더를 선택하거나 ZIP을 올리면 격리된 로컬 작업공간을 만든다. AI는 해당 작업공간의 허용 파일만 읽어 분석하고, 파일 수정/삭제를 제안한다. **변경은 미리보기와 사유를 확인한 뒤 사용자가 승인해야 적용된다.**

| 제한 | 기준 |
|---|---:|
| 개별 파일 | 최대 50MB |
| 폴더 업로드 | 총 100MB, 최대 500개 파일 |
| ZIP 업로드 | 압축 상태 100MB, 최대 2,000개 항목 |
| ZIP 해제 | 총 500MB, 파일당 50MB, 압축률 100:1 이하 |
| 작업공간 누적 | 500MB |
| AI 분석 입력 | 최대 80개 파일, 총 80,000자, 파일당 512KB |
| 변경 제안 | 요청당 최대 20개, 파일 수정당 512KB |

작업공간은 지원 문서 형식과 HTML/CSS, JavaScript/TypeScript, Python, SQL, Java, Go, Rust, C/C++, C#, PHP, Ruby 및 SVG 등 텍스트 소스 파일을 지원한다. PNG/JPG/GIF/WEBP/ICO는 저장하고 작은 이미지 미리보기만 제공한다. 실행 파일과 바이너리는 지원하지 않는다.

- 코드/문서는 읽고 수정할 수 있지만 실행하지 않는다.
- `.env`, credentials, 키/인증서 파일은 AI 입력에서 제외하고 텍스트의 토큰/비밀번호 패턴은 마스킹한다.
- `.git`, `node_modules`, 빌드 결과, 가상환경, 캐시 디렉터리는 폴더 업로드에서 제외한다.
- ZIP 경로 탈출, 심볼릭 링크, 암호화 ZIP, 압축 폭탄을 차단한다.
- 작업공간 밖의 PC 경로에는 접근하지 않는다.
- 이미지 에셋은 보관하고 2MB 이하만 미리보기한다. 현재 이미지 자체는 AI 분석에 보내지 않는다.
- 변경 적용 전에 원본 SHA-256을 다시 확인해 업로드 후 바뀐 파일은 덮어쓰지 않는다.
- 작업공간 전체 삭제는 별도 확인을 요구한다.

작업공간 파일은 `backend/workspaces/{workspace-id}`에 저장되며 서버 재시작 후에도 남는다. 미적용 변경 제안은 서버 재시작 시 만료된다.

---

## HTML 웹 실행

두 서버를 별도 프로세스로 시작해 현재 터미널이 닫혀도 계속 실행되게 한다.

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

브라우저에서 `http://127.0.0.1:5500`을 연다.

실행 로그와 PID 정보는 `%TEMP%\documind`에 저장된다. 서버 종료:

```powershell
powershell -ExecutionPolicy Bypass -File .\stop.ps1
```

HTML 화면은 다음 기능을 제공한다.

- 지원 문서 형식 파일 선택 및 드래그 앤 드롭
- 50MB 문서 파일 크기 사전 검증
- 폴더/ZIP 작업공간 업로드와 파일 탐색/읽기
- Azure OpenAI 분석 및 변경 전/후 제안, 승인 적용
- 업로드 중 상태 표시
- FastAPI 업로드 성공/실패 메시지 표시
- API 연결 상태 표시
- `.git`, `node_modules`, 빌드 산출물, `.env` 등 제외

프론트엔드 파일은 [web/index.html](web/index.html), [web/styles.css](web/styles.css), [web/app.js](web/app.js)로 구성한다.

## 테스트

```powershell
Push-Location backend
python -m pip install -r requirements-dev.txt
python -m pytest -q
Pop-Location
```

파서 회귀 테스트는 TXT/CSV/JSON/YAML/TOML/XML/HTML/RTF, DOCX/PPTX/XLSX/XLS, ODT/ODS/EPUB 및 ZIP 경로 공격 차단을 확인한다.

---

## API 핵심 목록

| Method | Endpoint | 설명 |
|---|---|---|
| `POST` | `/api/auth/signup` | 회원가입 |
| `POST` | `/api/auth/login` | 로그인 |
| `POST` | `/api/documents` | 파일 업로드 |
| `GET` | `/api/documents` | 문서 목록 |
| `GET` | `/api/documents/{id}/status` | 처리 상태 |
| `DELETE` | `/api/documents/{id}` | 문서 삭제 |
| `POST` | `/api/documents/{id}/retry` | 처리 재시도 |
| `POST` | `/api/questions` | 질문/답변 생성 |
| `GET` | `/api/conversations` | 질문 기록 |
| `POST` | `/api/conversations/{id}/feedback` | 답변 평가 |
| `POST` | `/api/workspaces` | 폴더 업로드 |
| `POST` | `/api/workspaces/archive` | ZIP 안전 추출 |
| `GET` | `/api/workspaces/{id}/files` | 작업공간 파일 목록 |
| `GET` | `/api/workspaces/{id}/file?path=...` | 파일 미리보기 |
| `POST` | `/api/workspaces/{id}/assistant` | 파일 분석/변경안 생성 |
| `POST` | `/api/workspaces/{id}/changes/{changeId}/apply` | 승인된 쓰기/삭제 적용 |
| `DELETE` | `/api/workspaces/{id}` | JSON `{ "confirm": true }` 승인 후 작업공간 전체 삭제 |
| `GET` | `/api/health` | 서버 상태 |

모든 보호 API는 `Authorization: Bearer <token>`을 사용한다.

---

## 개발 순서

1. 정적 HTML/CSS/JavaScript와 FastAPI 실행
2. Azure CLI를 통한 Azure OpenAI 안전 연결
3. PDF/Office/텍스트 문서 업로드, 추출, 질문/출처
4. 폴더/ZIP 격리 작업공간 생성
5. 파일 목록/읽기 및 안전한 ZIP 추출
6. Azure OpenAI 변경 제안/검토/승인 적용
7. 경로 탈출, ZIP 폭탄, 비밀정보 필터 테스트
8. PostgreSQL/pgvector 영속 저장 연결
9. 이미지 VLM 및 영상 키프레임/ASR 확장

---

## MVP 완료 기준

- 지원 문서 형식을 업로드하고 파서가 텍스트와 위치 출처를 추출한다.
- 잘못된 확장자, MIME, 파일 시그니처, 크기를 차단한다.
- 문서가 `ready` 상태로 처리된다.
- 처리 완료 문서에 질문할 수 있다.
- 답변에 실제 출처가 표시된다.
- 근거 없는 질문에 추측으로 답하지 않는다.
- AI 변경안은 사용자 승인 전 적용되지 않는다.
- 작업공간 경계를 벗어난 경로는 읽기/쓰기/삭제할 수 없다.
- ZIP 경로 탈출과 압축 폭탄 파일이 거부된다.
- 핵심 사용자 흐름 테스트가 통과한다.

자세한 제품 기준은 [PRD.md](PRD.md), 구현 기준은 [TRD.md](TRD.md)를 참고한다.
