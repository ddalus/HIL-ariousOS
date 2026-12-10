
import json
import hmac
import os

from fastapi import Header, HTTPException


def authenticate_user(
    x_api_key: str | None = Header(default=None, alias="X-API-Key")
) -> str | None:

    auth_file = os.getenv("HIL_AUTH_FILE")

    # authentication disabled for existing local tests
    if not auth_file:
        return None

    if not x_api_key:
        raise HTTPException(401, "Missing API key")

    try:
        with open(auth_file, "r", encoding="utf-8") as file:
            users = json.load(file)
    except (OSError, json.JSONDecodeError):
        raise HTTPException(503, "Authentication configuration unavailable")

    if not isinstance(users, dict):
        raise HTTPException(503, "Invalid authentication configuration")

    for user_id, token in users.items():
        if isinstance(token, str) and hmac.compare_digest(token, x_api_key):
            return user_id

    raise HTTPException(401, "Invalid API key")
