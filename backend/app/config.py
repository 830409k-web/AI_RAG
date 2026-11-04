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

    google_drive_root_folder_id: str = ""
    google_drive_credentials_path: Path = Path("secrets/google/credentials.json")
    google_drive_token_path: Path = Path("secrets/google/token.json")
    google_drive_download_dir: Path = Path("tmp/documents")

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
