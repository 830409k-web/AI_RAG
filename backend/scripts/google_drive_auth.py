"""호스트(PC)에서 최초 Google Drive OAuth 인증을 실행합니다.

사용 예:

  cd backend
  pip install -r requirements.txt
  $env:GOOGLE_DRIVE_CREDENTIALS_PATH="../secrets/google/credentials.json"
  $env:GOOGLE_DRIVE_TOKEN_PATH="../secrets/google/token.json"
  python scripts/google_drive_auth.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# `python scripts/google_drive_auth.py`로 실행해도 app 패키지를 찾도록 함
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.integrations.google_drive.google_drive_auth import run_local_oauth_flow


def main() -> None:
    creds = run_local_oauth_flow()
    print("OAuth 성공. token 저장 완료.")
    print(f"expiry: {creds.expiry}")


if __name__ == "__main__":
    main()
