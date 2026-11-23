from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from app.config import settings

# Drive 파일 읽기/다운로드 최소 권한 (READ ONLY)
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


class GoogleDriveAuthError(Exception):
    pass


def credentials_file_exists() -> bool:
    return settings.google_drive_credentials_path.exists()


def token_file_exists() -> bool:
    return settings.google_drive_token_path.exists()


def load_credentials(*, allow_refresh: bool = True) -> Credentials | None:
    token_path = settings.google_drive_token_path
    if not token_path.exists():
        return None

    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if allow_refresh and creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        save_credentials(creds)
    return creds


def save_credentials(creds: Credentials) -> None:
    token_path = settings.google_drive_token_path
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")


def run_local_oauth_flow() -> Credentials:
    credentials_path = settings.google_drive_credentials_path
    if not credentials_path.exists():
        raise GoogleDriveAuthError(
            f"OAuth client secrets 파일이 없습니다: {credentials_path}"
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
    creds = flow.run_local_server(port=0)
    save_credentials(creds)
    return creds


def get_valid_credentials(*, interactive: bool = False) -> Credentials:
    if not credentials_file_exists():
        raise GoogleDriveAuthError(
            "GOOGLE_DRIVE_CREDENTIALS_PATH 파일이 없습니다. "
            "Google Cloud OAuth Desktop client JSON을 배치하세요."
        )

    creds = load_credentials()
    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        save_credentials(creds)
        return creds

    if interactive:
        return run_local_oauth_flow()

    raise GoogleDriveAuthError(
        "Google Drive OAuth 토큰이 없거나 만료되었습니다. "
        "호스트에서 google_drive_auth.py 스크립트로 최초 인증을 실행하세요."
    )


def get_auth_status() -> dict:
    if not credentials_file_exists():
        return {
            "authenticated": False,
            "credentials_present": False,
            "token_present": token_file_exists(),
            "reason": "missing_credentials_file",
            "detail": str(settings.google_drive_credentials_path),
        }
    if not token_file_exists():
        return {
            "authenticated": False,
            "credentials_present": True,
            "token_present": False,
            "reason": "missing_token_file",
            "detail": str(settings.google_drive_token_path),
        }

    try:
        creds = get_valid_credentials(interactive=False)
        return {
            "authenticated": True,
            "credentials_present": True,
            "token_present": True,
            "reason": None,
            "detail": None,
            "token_path": str(settings.google_drive_token_path),
            "expiry": creds.expiry.isoformat() if creds.expiry else None,
        }
    except GoogleDriveAuthError as exc:
        return {
            "authenticated": False,
            "credentials_present": True,
            "token_present": True,
            "reason": "invalid_or_expired_token",
            "detail": str(exc),
        }


def clear_token_file() -> bool:
    """저장된 OAuth 토큰을 삭제합니다. 다음 동기화 전 호스트에서 재인증이 필요합니다."""
    token_path = settings.google_drive_token_path
    if not token_path.exists():
        return False
    token_path.unlink()
    return True
