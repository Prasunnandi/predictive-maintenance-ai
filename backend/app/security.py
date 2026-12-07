"""JWT RBAC, AOB_READONLY enforcement, HMAC telemetry signature validation, and rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Deque, Dict, Optional

import jwt
from fastapi import Header, HTTPException

VALID_ROLES = {"operator", "reliability_engineer", "admin", "agent"}


def _jwt_secret() -> str:
    return os.getenv("PREDIX_JWT_SECRET", "predix-dev-secret-change-in-production")


def _hmac_secret() -> str:
    return os.getenv("PREDIX_HMAC_SECRET", "predix-edge-hmac-secret-dev")


def is_readonly_mode() -> bool:
    return os.getenv("AOB_READONLY", "0").strip() == "1"


@dataclass
class ActorContext:
    actor_id: str
    role: str
    authenticated: bool


def issue_jwt_token(actor_id: str, role: str, ttl_seconds: int = 3600) -> str:
    norm_role = role.strip().lower()
    if norm_role not in VALID_ROLES:
        raise ValueError(f"Unsupported role '{role}'. Must be one of {sorted(VALID_ROLES)}")
    now = int(time.time())
    payload = {
        "sub": actor_id,
        "role": norm_role,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    return jwt.encode(payload, _jwt_secret(), algorithm="HS256")


def decode_jwt_token(token: str) -> ActorContext:
    try:
        payload = jwt.decode(token, _jwt_secret(), algorithms=["HS256"])
        role = str(payload.get("role", "operator")).lower()
        if role not in VALID_ROLES:
            raise HTTPException(status_code=403, detail=f"Invalid token role: {role}")
        return ActorContext(
            actor_id=str(payload.get("sub", "unknown")),
            role=role,
            authenticated=True,
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail=f"Invalid or expired JWT token: {exc}") from exc


def resolve_actor(
    authorization: Optional[str] = Header(default=None),
    x_actor_role: Optional[str] = Header(default=None),
    x_actor_id: Optional[str] = Header(default=None),
) -> ActorContext:
    """Resolve actor from Bearer JWT (preferred) or explicit role headers for local demos."""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        return decode_jwt_token(token)

    role = (x_actor_role or "operator").strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=403, detail=f"Unsupported role: {role}")
    actor_id = (x_actor_id or f"demo-{role}").strip()
    return ActorContext(actor_id=actor_id, role=role, authenticated=False)


def enforce_write_allowed(actor: ActorContext) -> None:
    if is_readonly_mode():
        raise HTTPException(
            status_code=403,
            detail="AOB_READONLY=1 is active: write operations are blocked in shadow/audit mode.",
        )


def compute_hmac_signature(raw_bytes: bytes) -> str:
    return hmac.new(_hmac_secret().encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()


def verify_hmac_signature(raw_bytes: bytes, signature: Optional[str]) -> bool:
    if not signature:
        return False
    expected = compute_hmac_signature(raw_bytes)
    return hmac.compare_digest(expected, signature.strip().lower())


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int = 300, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                raise HTTPException(status_code=429, detail="Rate limit exceeded")
            q.append(now)
