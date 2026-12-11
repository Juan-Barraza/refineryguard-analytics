"""The Core authenticates user requests before calling the private analytics API."""

import hmac
import os
from typing import Annotated

from fastapi import Header, HTTPException


def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
    configured = os.environ.get("ANALYTICS_TOKEN")
    scheme, separator, token = (authorization or "").partition(" ")
    authenticated = (
        configured and separator and scheme.lower() == "bearer"
        and hmac.compare_digest(token.encode(), configured.encode())
    )
    if not authenticated:
        raise HTTPException(401, "Invalid bearer token.", headers={"WWW-Authenticate": "Bearer"})
