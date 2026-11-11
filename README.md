# DocuMind

> 업로드한 문서를 검색하고, 근거와 함께 답변받는 AI 지식관리 서비스

---

## 빠른 요약

| 항목 | 내용 |
|---|---|
| 해결 문제 | 문서/코드 폴더를 읽고 분석하며 근거를 확인하기 어려움 |
| 문서 형식 | 128개 확장자: PDF/Office/전자책, 데이터·설정·로그, 주요 프로그래밍 언어 소스, Jupyter Notebook |
| 작업공간 | 문서 질문과 근거 확인, 개별 파일 AI 수정, 폴더/ZIP 작업공간 편집 |
| 계정 | 닉네임/비밀번호 가입, 게스트 모드, 기존 이메일 계정 호환, 계정별 데이터 분리 |
| 핵심 기능 | 문서 처리, Azure OpenAI 질문, 출처 표시, 검토·승인 기반 파일 수정 |
| 처리 흐름 | 업로드 -> 검증/파싱 -> 청크 -> 키워드/AI 의미 검색 -> 출처 답변 |
| 기술 스택 | HTML/CSS/JavaScript, FastAPI, Azure OpenAI |
| 파일 제한 | 일반 문서 50MB, 폴더 100MB, ZIP 압축 해제 500MB |
| 확장 계획 | 이미지 VLM 2차, 영상 VLM+ASR 3차 |
| 핵심 차별점 | 업로드 자료 검색, 답변별 출처·발췌 확인, 근거 부족 시 답변 유보, 승인 기반 수정 |
| 주요 사용자 | 학생·교사, 개발자, 문서 검색·검토가 잦은 소규모 팀 |
| 수익 모델 | 무료/유료 플랜을 계획 중이며, 현재 결제와 구독 기능은 미구현 |

```text
로그인 -> 파일 업로드 -> 처리 완료 -> 질문 -> 답변과 출처 확인
```

---

## 제품 포지셔닝과 사업 모델

DocuMind는 파일을 단순 요약하는 챗봇이 아니라, 사용자가 올린 자료에서 관련 근거를 찾고 답변의 출처 위치까지 확인하도록 돕는 문서 작업공간이다. 일반 대화형 AI도 파일을 다룰 수 있지만, DocuMind는 계정별 자료 검색, 출처 확인, 근거 부족 시 추측을 유보하는 흐름, 승인 후 수정 적용에 초점을 둔다. 인용은 검토 가능성을 높이지만 오류나 환각을 완전히 제거한다고 보장하지 않는다.

주요 대상은 강의자료·논문을 다루는 학생과 교사, 코드와 프로젝트 파일을 다루는 개발자, 문서 검색·검토·수정이 잦은 소규모 팀이다.

수익 모델은 무료와 유료 플랜을 나누는 방식으로 계획한다. 업로드 크기, 일일 사용량, 저장 공간, 팀 기능을 플랜별 차등 항목으로 검토한다. **현재는 결제, 구독, 플랜별 사용량 제한이 구현되지 않았으며 구체 요금과 한도도 확정되지 않았다.**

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
- 같은 사용자에게 이미 등록된 SHA-256 파일은 새 복사본을 만들지 않고 기존 문서를 반환해 목록을 갱신한다.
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

### 2.1 근거 중심 답변

처리 완료된 사용자의 파일에서 질문 관련 청크를 먼저 검색한다. 답변에는 선택된 출처와 위치를 함께 표시하며, 유효한 출처가 없으면 근거 부족을 안내한다. AI 호출이 실패하면 검색 발췌를 답변처럼 내보내지 않고 답변 생성을 보류한다. 이 방식은 검증을 돕지만 모든 오류나 환각이 사라지는 것을 보장하지 않는다.

- 1,800자 이하 섹션은 줄바꿈과 Markdown 목록을 유지한 단일 청크로 저장한다.
- 더 긴 섹션은 줄/공백 경계를 우선해 1,800자 안팎으로 나누고, 인접 청크에 240자 중첩을 둔다.
- 모델에 보내는 청크 발췌는 최대 1,800자이며, 긴 청크는 앞부분과 마지막 부분을 함께 포함한다.
- AI 답변은 초안 생성 후 별도 검증 호출에서 질문·인용 근거를 다시 대조한다. 검증 실패 시에만 세 번째 호출로 전체 후보를 사용해 수정하며, 그래도 검증되지 않으면 근거 부족으로 답한다. 일반 질문은 모델 호출 2회, 재검증이 필요한 경우 최대 3회다.

### 3. 개별 문서 수정

문서 목록의 `AI 수정`에서 변경을 요청하고, 변경 전/후를 검토한 다음 `수정 승인 및 적용`을 눌러 반영한다.

- TXT, Markdown, CSV, JSON, YAML 등 UTF-8 텍스트 문서는 승인 후 업로드 원본을 수정한다.
- PDF, Office, EPUB, RTF 등 구조화 형식은 원본을 보존하고 추출 텍스트 기반 Markdown 수정본을 새 문서로 만든다.
- 문서/작업공간 파일은 AI 읽기·미리보기·수정 출력 최대 1MiB(1,048,576바이트), 문서 수정 입력 최대 1,048,576자까지 지원한다. 큰 기존 코드 파일은 전체 재생성 대신 고유 구간 패치를 적용한다. 승인 시 PC 저장 위치를 고르며, 기존 파일이 업로드 후 바뀌었으면 용량을 보여주고 덮어쓰기 확인을 별도로 받는다.
- 제안에는 파일 경로/이름, 기존 용량, 변경 후 용량을 표시한다. 브라우저는 업로드 당시 PC 절대 경로를 노출하지 않으므로 사용자가 저장 파일 또는 폴더를 직접 선택해야 한다.
- 수정 제안 생성 후 원본 해시가 바뀌면 적용을 거부하고 다시 제안하도록 한다.
- Office 파일의 레이아웃/서식 보존 편집은 지원하지 않는다.

### 4. 질문과 답변

STEP 02의 `질문 / 수정 요청` 전환을 사용한다. 질문 모드는 출처가 포함된 답변을 만들고, 수정 요청 모드는 업로드 문서를 선택해 변경안과 전/후 비교를 표시한다. 수정은 사용자가 승인해야 적용된다.

1. 처리 완료된 사용자의 청크를 키워드로 우선 찾는다.
2. 점수가 가장 높은 문서 하나를 선택하고 서버에서 해당 문서의 전체 청크를 검색한다. 최대 40,000자까지 키워드 관련 청크 또는 문서 전체의 균등 샘플을 첫/마지막 청크와 함께 Azure OpenAI에 전달한다.
3. 답변 아래에 전체 검색 청크 수와 AI에 실제 전달한 청크 수를 표시한다.
4. Azure OpenAI가 질문과 실제 의미상 관련 있는 청크 ID만 선택한다.
5. 선택된 출처가 있을 때만 grounded 답변으로 표시한다.
6. 출처가 선택되지 않으면 근거 부족 메시지를 반환한다.

답변 출처는 파일 형식에 따라 다음처럼 표시한다.

- PDF: 문서명 + 페이지 번호
- Markdown: 문서명 + 청크 위치
- 이미지: 파일명 + 이미지 ID
- 영상: 파일명 + 시간 구간

---

## 파일 지원 로드맵

| 단계 | 지원 형식 | 처리 방식 |
|---|---|---|
| MVP 문서 파싱 | 128개 확장자: PDF/Office/ODF/EPUB, 데이터·설정·로그, Python/JavaScript/TypeScript/Java/C/C++/C#/Go/Rust 등 | 형식별 텍스트 추출과 구조적 출처; 전체 목록은 앱 도움말/API 제공 |
| Jupyter Notebook | `.ipynb` | Markdown/code/raw 셀만 추출하고 실행 출력은 제외 |
| MVP 작업공간 에셋 | PNG/JPG/JPEG/GIF/WEBP/ICO, ZIP | 이미지 안전 보관/작은 미리보기, ZIP 격리 추출 |
| 2차 | 이미지 OCR/VLM, 스캔 PDF OCR | 시각 콘텐츠 검색 |
| 3차 | MP4, MOV, WEBM | 키프레임 + ASR + 자막 + VLM |
| 차단 | EXE, DLL, SYS, APK, DEB, ISO, JAR, RAW 등 실행/바이너리 형식 | 실행/마운트하지 않음 |

문서 업로드의 코드/스크립트는 UTF-8 텍스트로만 읽으며 실행하지 않는다. 작업공간은 별도 허용 목록을 적용해 `.bat`, `.cmd`, `.psm1` 등을 거부한다. 레거시 `.doc`/`.ppt`는 MVP 미지원이다. Office 프로그램 자동화에 의존하지 않는 안전한 파서를 검증한 뒤 추가한다. ZIP 기반 문서는 압축을 풀어 디스크에 쓰지 않고 컨테이너 검증 후 파싱하며, 매크로/VBA·OLE 임베딩·ActiveX·외부 링크가 있으면 거부한다.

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
					 SQLite + JSON  File Storage   Azure OpenAI
					 account/state  (local/App     (chat)
					 snapshot       Service /home)
```

| 영역 | 기술 |
|---|---|
| Frontend | Static HTML, CSS, JavaScript |
| Backend | FastAPI, Python |
| Database | SQLite 계정/세션 DB, JSON 문서·대화 상태 스냅샷 |
| Storage | 로컬 `backend/storage`, 운영 App Service `/home/data` |
| AI | Azure OpenAI (`gpt-4.1-mini-gs`) |
| Test | Pytest, Playwright |
| Local | Docker Compose |

### 현재 구현 상태

- 닉네임/비밀번호 가입과 7일 세션을 제공한다. 신규 가입에는 이메일이 필요하지 않으며, 기존 이메일 계정은 계속 이메일로 로그인할 수 있다. 비밀번호는 PBKDF2-HMAC-SHA256으로 해시하고, 세션 토큰은 HttpOnly 쿠키로 전달한다.
- 게스트는 7일 동안 사용할 수 있고, 그 전에 계정으로 전환하면 같은 사용자 ID를 유지해 문서와 기록을 보존한다. 만료된 게스트의 문서·작업공간은 다음 인증 요청 또는 서버 시작 시 정리한다.
- 계정 설정에서 현재 비밀번호를 확인한 뒤 비밀번호를 변경할 수 있다. 변경 시 다른 기기의 세션은 종료된다. 이메일 복구는 제공하지 않는다.
- 문서·질문 기록·작업공간 API는 로그인 사용자 소유 데이터만 반환한다.
- 128개 문서 확장자 업로드/삭제와 형식별 텍스트 추출, Azure OpenAI 답변이 동작한다. 같은 파일은 기존 문서를 재사용하며, 코드/설정/로그는 텍스트로만 읽고 `.ipynb` 출력은 제외한다.
- 도움말에서 지원 형식을 검색하고 용량을 확인하며, 설정에서 목록 표시 수, 작업공간 자동 열기, 로그인 후 도움말 표시를 브라우저별로 저장한다.
- 업로드한 단일 텍스트 문서는 원본 수정, PDF/Office 등은 Markdown 수정본 생성을 지원하며 모두 사용자 승인 후 반영한다.
- 폴더/ZIP 작업공간은 파일 목록과 미리보기를 제공하고, Azure OpenAI가 쓰기/삭제 변경안을 제안한다. 실제 반영은 승인 후 수행한다.
- 계정과 세션은 SQLite에 저장한다. 로컬 기본 경로는 `backend/storage`; Azure에서는 `DOCUMIND_DATA_DIR=/home/data` 아래에 저장한다.
- 문서/질문 상태는 `storage/documind-state.json` 스냅샷으로 저장하고 시작 시 복원한다. 원본 파일은 `storage/{user_id}/{document_id}`에, 작업공간 파일은 `workspaces/{workspace_id}`에 저장한다.
- 변경 제안 상태는 메모리에만 있어 API 재시작 후 만료된다. 문서 상태, 계정 데이터와 원본/작업공간 파일은 설정된 저장 경로에 유지된다.
- 검색은 키워드 우선, 무일치 시 Azure OpenAI 의미 기반 후보 선택으로 동작한다. 임베딩 및 PostgreSQL/pgvector 검색은 아직 연결 전이다.

### AI 연결

로컬 실행 스크립트는 Azure CLI 로그인 정보를 사용해 Azure OpenAI 키를 프로세스 메모리에서 가져온다. 배포 환경은 시스템 할당 Managed Identity를 사용하며 앱 설정에 API 키를 저장하지 않는다. 키는 `.env`나 로그 파일에 기록하지 않는다.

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
| AI 분석 입력 | 최대 80개 파일, 총 1,048,576자, 파일당 1MiB |
| 변경 제안 | 요청당 최대 20개, 파일 수정당 1MiB |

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

## Azure 배포

- 앱: [DocuMind Azure Web App](https://azapp5zsqp6ssyr2k6.azurewebsites.net)
- 구성: Korea Central Linux App Service, Basic B1, Python 3.12, 단일 인스턴스
- 저장 경로: `/home/data` (`DOCUMIND_DATA_DIR`)
- 배포 결정과 마지막 검증 내역: [.azure/summary.copilotmd](.azure/summary.copilotmd)
- B1은 유료 요금제이며 Azure OpenAI 토큰 사용료는 별도다.

## 테스트

```powershell
Push-Location backend
python -m pip install -r requirements-dev.txt
python -m pytest -q
Pop-Location
```

파서 회귀 테스트는 현재 지원하는 128개 확장자 각각의 추출 결과에 마지막 줄 sentinel이 보존되는지 확인한다. 긴 Markdown의 끝부분 검색, 작은 Markdown의 줄 구조 보존, Office/ODF/EPUB 컨테이너 검증 및 ZIP 경로 공격 차단도 포함한다.

---

## API 핵심 목록

| Method | Endpoint | 설명 |
|---|---|---|
| `POST` | `/api/auth/register` | 이메일 계정 가입 |
| `POST` | `/api/auth/login` | 로그인 |
| `POST` | `/api/auth/guest` | 7일 게스트 세션 생성 |
| `POST` | `/api/auth/upgrade` | 게스트 데이터를 유지하며 이메일 계정으로 전환 |
| `POST` | `/api/auth/change-password` | 현재 비밀번호 확인 후 비밀번호 변경 및 세션 갱신 |
| `POST` | `/api/documents` | 파일 업로드 |
| `GET` | `/api/documents` | 문서 목록 |
| `GET` | `/api/documents/{id}/status` | 처리 상태 |
| `GET` | `/api/documents/{id}/download` | 승인된 수정 내용을 포함한 문서 다운로드 |
| `DELETE` | `/api/documents/{id}` | 문서 삭제 |
| `POST` | `/api/documents/{id}/retry` | 처리 재시도 |
| `POST` | `/api/questions` | `document_id`로 선택한 문서에 질문/답변 생성 |
| `GET` | `/api/conversations` | 질문 기록 |
| `POST` | `/api/conversations/{id}/feedback` | 답변 평가 |
| `POST` | `/api/workspaces` | 폴더 업로드 |
| `POST` | `/api/workspaces/archive` | ZIP 안전 추출 |
| `GET` | `/api/workspaces/{id}/files` | 작업공간 파일 목록 |
| `GET` | `/api/workspaces/{id}/download` | 사용자 파일만 포함한 작업공간 ZIP 다운로드 |
| `GET` | `/api/workspaces/{id}/file?path=...` | 파일 미리보기 |
| `POST` | `/api/workspaces/{id}/assistant` | 파일 분석/변경안 생성 |
| `POST` | `/api/workspaces/{id}/changes/{changeId}/apply` | 승인된 쓰기/삭제 적용 |
| `DELETE` | `/api/workspaces/{id}` | JSON `{ "confirm": true }` 승인 후 작업공간 전체 삭제 |
| `GET` | `/api/health` | 서버 상태 |
| `GET` | `/api/capabilities` | 지원 확장자, 파일 크기와 계정별 업로드 한도 |

보호 API는 로그인 응답이 설정하는 HttpOnly 세션 쿠키를 사용한다. 브라우저 요청은 `credentials: include`로 쿠키를 전달한다.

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
