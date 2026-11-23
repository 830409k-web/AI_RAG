# Company AI RAG — Phase 1

Google Drive 기반 사내 AI RAG 시스템의 **백엔드 기본 인프라**입니다.

- FastAPI (Docker Compose)
- **기존** PostgreSQL 컨테이너 `PostgresSQL` + 전용 DB `company_ai_rag` + pgvector

## 아키텍처 (DB)

```
PostgresSQL (기존, 포트 5432)
├── cardguard, invoice, … (기존 DB — 변경 없음)
└── company_ai_rag (RAG 전용)
      └── pgvector 확장
```

FastAPI는 **`company_ai_rag`에만** 연결합니다.

## 사전 준비

- Docker Desktop 실행
- 기존 PostgreSQL 컨테이너 `PostgresSQL`이 **running** 상태

## 1. 환경 변수

```powershell
copy .env.example .env
```

`POSTGRES_PASSWORD`는 `rag_user` 계정 비밀번호와 동일해야 합니다.

## 2. 실행

프로젝트 루트(`AI_RAG`)에서:

```powershell
docker compose up -d --build
```

## 3. 확인

| URL | 설명 |
|-----|------|
| http://localhost:8000/health | 서버 상태 |
| http://localhost:8000/health/db | DB + pgvector |
| http://localhost:8000/docs | API 문서 |

```powershell
Invoke-RestMethod http://localhost:8000/health/db
```

`/health/db`에서 `postgresql.connected`, `pgvector.extension_installed`, `pgvector.smoke_test_passed`가 모두 `true`이면 정상입니다.

## 4. 중지

```powershell
docker compose down
```

(RAG FastAPI 컨테이너만 중지합니다. `PostgresSQL`은 건드리지 않습니다.)

## DB / pgvector (운영 참고)

- RAG DB 생성 SQL: `backend/db/setup_company_ai_rag.sql`
- 기존 `postgres:16-alpine` 이미지에는 pgvector가 기본 포함되지 않습니다. 서버에 확장 파일을 설치한 뒤 **`company_ai_rag`에서만** `CREATE EXTENSION vector`를 실행합니다.
- **기존 DB에는 pgvector를 설치하지 않습니다.**

## 포트

- **8000**: FastAPI
- PostgreSQL **5432**: 기존 `PostgresSQL` 컨테이너 (다른 프로젝트와 공유)

8000이 사용 중이면 `.env`의 `API_PORT`를 변경하세요.

## Phase 2-1: RAG 문서 테이블

서버 시작 시 **Alembic**으로 `company_ai_rag`에 테이블을 생성/갱신합니다.

수동 실행 (선택):

```powershell
docker compose exec backend alembic upgrade head
```

스키마 확인: http://localhost:8000/health/rag-schema

환경 변수: `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION` (기본 1536)

## Phase 2-2: Google Drive (READ ONLY)

개인 Google 계정 OAuth로 **AI-RAG** 폴더의 PDF를 탐색·등록합니다.

### Google Cloud에서 준비할 것

1. [Google Cloud Console](https://console.cloud.google.com/) 프로젝트 생성
2. **Google Drive API** 사용 설정
3. **OAuth 동의 화면** 구성 (External, 테스트 사용자에 본인 Gmail 추가)
4. **OAuth 클라이언트 ID** → 유형 **데스크톱 앱** → JSON 다운로드
5. JSON을 `secrets/google/credentials.json`으로 저장 (Git에 올리지 않음)

### OAuth 최초 인증 (PC에서 1회)

```powershell
cd backend
pip install -r requirements.txt
$env:GOOGLE_DRIVE_CREDENTIALS_PATH="../secrets/google/credentials.json"
$env:GOOGLE_DRIVE_TOKEN_PATH="../secrets/google/token.json"
python scripts/google_drive_auth.py
```

브라우저에서 Google 로그인 후 `secrets/google/token.json`이 생성됩니다.

### 환경 변수

`.env`에 **AI-RAG 폴더 ID** 설정:

`GOOGLE_DRIVE_ROOT_FOLDER_ID=`

(Drive에서 AI-RAG 폴더 URL의 `folders/` 뒤 ID)

### API

| URL | 설명 |
|-----|------|
| http://localhost:8000/health/drive | Drive 인증·루트 폴더 확인 |
| http://localhost:8000/drive/files | PDF 목록 |
| http://localhost:8000/drive/sync | `documents` 테이블 동기화 (POST) |
| http://localhost:8000/drive/files/{file_id}/download?file_name=... | PDF 임시 다운로드 (POST) |

## Phase 2-3: PDF 추출 / chunk / embedding

수동 처리 API:

```powershell
# 1) Drive 목록 → documents 등록
Invoke-RestMethod -Method Post http://localhost:8000/drive/sync

# 2) 신규/변경 문서만 추출·청크·임베딩
Invoke-RestMethod -Method Post http://localhost:8000/drive/process
```

필요 환경변수: `GEMINI_API_KEY`  
확인: http://localhost:8000/health/gemini

## Phase 2 이후 (예정)

RAG 검색, Gemini 답변, Google Chat, 자동 스케줄
