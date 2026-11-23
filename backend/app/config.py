from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    postgres_user: str = "rag_user"
    postgres_password: str = "change_me"
    postgres_db: str = "company_ai_rag"
    postgres_host: str = "PostgresSQL"
    postgres_port: int = 5432

    api_host: str = "0.0.0.0"
    api_port: int = 8000

    embedding_model: str = "gemini-embedding-2"
    embedding_dimension: int = 1536
    gemini_api_key: str = ""
    gemini_api_key_2: str = ""
    gemini_api_key_3: str = ""
    gemini_api_key_4: str = ""
    gemini_api_key_5: str = ""
    gemini_ocr_model: str = "gemini-3.8-flash"
    gemini_chat_model: str = "gemini-3.5-flash"

    chunk_size: int = 1200
    chunk_overlap: int = 150
    rag_top_k: int = 5
    rag_min_score: float = 0.35

    google_drive_root_folder_id: str = ""
    google_drive_credentials_path: Path = Path("secrets/google/credentials.json")
    google_drive_token_path: Path = Path("secrets/google/token.json")
    google_drive_download_dir: Path = Path("tmp/documents")

    # Drive 자동 동기화 (분 단위, 최소 5분)
    drive_sync_enabled: bool = True
    drive_sync_interval_minutes: int = 60

    # Google Chat 앱 웹훅
    google_chat_skip_verify: bool = False
    google_chat_audience_url: str = ""
    google_chat_service_account_email: str = ""

    # 채팅 화면 표시 이름
    app_display_name: str = "회사문서 AI"

    # 설정 화면 관리자 비밀번호
    settings_admin_password: str = "change_me_settings"
    settings_session_secret: str = "change_me_session_secret"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
