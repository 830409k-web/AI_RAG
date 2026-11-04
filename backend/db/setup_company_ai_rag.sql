-- 기존 PostgreSQL 컨테이너(PostgresSQL)에서 superuser(cardguard)로 1회 실행.
-- 다른 database의 데이터/테이블은 변경하지 않습니다.
-- pgvector 바이너리는 PostgreSQL 16 Alpine 이미지에 별도 설치가 필요합니다(README 참고).

CREATE DATABASE company_ai_rag OWNER cardguard;

-- rag_user 비밀번호는 환경에 맞게 변경
DO $$
BEGIN
  CREATE ROLE rag_user WITH LOGIN PASSWORD 'change_me';
EXCEPTION
  WHEN duplicate_object THEN NULL;
END
$$;

GRANT CONNECT ON DATABASE company_ai_rag TO rag_user;

\c company_ai_rag

CREATE EXTENSION IF NOT EXISTS vector;

GRANT ALL ON SCHEMA public TO rag_user;
GRANT CREATE ON SCHEMA public TO rag_user;
