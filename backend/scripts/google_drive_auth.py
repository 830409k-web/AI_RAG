"""호스트(PC)에서 최초 Google Drive OAuth 인증을 실행합니다.

사용 예 (프로젝트 루트 AI_RAG):

  cd backend
  pip install -r requirements.txt
  set GOOGLE_DRIVE_CREDENTIALS_PATH=../secrets/google/credentials.json
  set GOOGLE_DRIVE_TOKEN_PATH=../secrets/google/token.json
  python -m scripts.google_drive_auth
"""

from app.integrations.google_drive.google_drive_auth import run_local_oauth_flow


def main() -> None:
    creds = run_local_oauth_flow()
    print("OAuth 성공. token 저장 완료.")
    print(f"expiry: {creds.expiry}")


if __name__ == "__main__":
    main()
