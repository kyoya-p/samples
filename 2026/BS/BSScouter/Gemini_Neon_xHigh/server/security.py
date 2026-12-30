"""Access control, role-based token verification, rate limiting, and upload guards."""

from __future__ import annotations

import hmac
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Optional, Set, Tuple

from fastapi import HTTPException, Request, WebSocket, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from .config import AUTH_MODE, MAX_UPLOAD_BYTES, RATE_LIMIT_BURST, RATE_LIMIT_RPS

# Role hierarchy: admin can access everything; camera/viewer access their own domains
ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "admin": {"admin", "camera", "viewer"},
    "camera": {"camera"},
    "viewer": {"viewer"},
}


@dataclass
class AuthContext:
    role: str
    via: str  # "header" | "bearer" | "query" | "lan_open"
    client_ip: str


class TokenAuthenticator:
    def __init__(self, tokens: Dict[str, str], auth_mode: str = AUTH_MODE):
        self.tokens = dict(tokens)
        self.auth_mode = auth_mode

    def _match_token(self, candidate: Optional[str]) -> Optional[str]:
        if not candidate:
            return None
        cand_b = candidate.encode("utf-8")
        for role, secret in self.tokens.items():
            if hmac.compare_digest(cand_b, secret.encode("utf-8")):
                return role
        return None

    def extract_token_from_request(self, request: Request) -> Tuple[Optional[str], str]:
        auth_hdr = request.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            return auth_hdr[7:].strip(), "bearer"
        api_key = request.headers.get("x-api-key")
        if api_key:
            return api_key.strip(), "header"
        q_tok = request.query_params.get("token")
        if q_tok:
            return q_tok.strip(), "query"
        c_tok = request.cookies.get("bs_token")
        if c_tok:
            return c_tok.strip(), "cookie"
        return None, "none"

    def extract_token_from_ws(self, ws: WebSocket) -> Tuple[Optional[str], str]:
        auth_hdr = ws.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            return auth_hdr[7:].strip(), "bearer"
        api_key = ws.headers.get("x-api-key")
        if api_key:
            return api_key.strip(), "header"
        q_tok = ws.query_params.get("token")
        if q_tok:
            return q_tok.strip(), "query"
        return None, "none"

    def verify_http(self, request: Request, required_role: str) -> AuthContext:
        client_ip = request.client.host if request.client else "unknown"
        token, via = self.extract_token_from_request(request)
        role = self._match_token(token)
        if role is not None:
            if required_role in ROLE_PERMISSIONS.get(role, set()):
                return AuthContext(role=role, via=via, client_ip=client_ip)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{role}' lacks required permission '{required_role}'.",
            )
        if self.auth_mode == "lan_open" and required_role in ("viewer", "camera"):
            return AuthContext(role=required_role, via="lan_open", client_ip=client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API token. Pass Authorization: Bearer <token>, X-API-Key, or ?token=.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    def verify_ws(self, ws: WebSocket, required_role: str) -> Optional[AuthContext]:
        client_ip = ws.client.host if ws.client else "unknown"
        token, via = self.extract_token_from_ws(ws)
        role = self._match_token(token)
        if role is not None and required_role in ROLE_PERMISSIONS.get(role, set()):
            return AuthContext(role=role, via=via, client_ip=client_ip)
        if self.auth_mode == "lan_open" and required_role in ("viewer", "camera"):
            return AuthContext(role=required_role, via="lan_open", client_ip=client_ip)
        return None


class TokenBucketRateLimiter:
    """Lightweight per-IP token bucket limiter (bounded table size to resist memory DoS)."""

    def __init__(self, rate: float = RATE_LIMIT_RPS, burst: int = RATE_LIMIT_BURST, max_clients: int = 256):
        self.rate = rate
        self.burst = float(burst)
        self.max_clients = max_clients
        self._buckets: Dict[str, Tuple[float, float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        if len(self._buckets) > self.max_clients:
            # Evict stale entries
            cutoff = now - 60.0
            self._buckets = {k: v for k, v in self._buckets.items() if v[1] > cutoff}
            if len(self._buckets) > self.max_clients:
                self._buckets.clear()
        tokens, last = self._buckets.get(key, (self.burst, now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        if tokens >= 1.0:
            self._buckets[key] = (tokens - 1.0, now)
            return True
        self._buckets[key] = (tokens, now)
        return False


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, limiter: TokenBucketRateLimiter):
        super().__init__(app)
        self.limiter = limiter

    async def dispatch(self, request: Request, call_next) -> Response:
        client_ip = request.client.host if request.client else "unknown"
        # Skip rate limiting for static assets and health probes
        path = request.url.path
        if path.startswith("/api/") and not self.limiter.allow(client_ip):
            return Response(
                content='{"detail":"Rate limit exceeded"}',
                status_code=429,
                media_type="application/json",
            )
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > MAX_UPLOAD_BYTES:
            return Response(
                content=f'{{"detail":"Payload exceeds max limit ({MAX_UPLOAD_BYTES} bytes)"}}',
                status_code=413,
                media_type="application/json",
            )
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp


def validate_image_bytes(data: bytes) -> None:
    if not data:
        raise HTTPException(status_code=400, detail="Empty image payload.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"Image exceeds max upload limit ({MAX_UPLOAD_BYTES} bytes).")
    # Check common magic headers (JPEG, PNG, WEBP, BMP)
    is_jpeg = data[:3] == b"\xff\xd8\xff"
    is_png = data[:8] == b"\x89PNG\r\n\x1a\n"
    is_webp = data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    is_bmp = data[:2] == b"BM"
    if not (is_jpeg or is_png or is_webp or is_bmp):
        raise HTTPException(status_code=415, detail="Unsupported image format. Send JPEG, PNG, WEBP, or BMP.")
