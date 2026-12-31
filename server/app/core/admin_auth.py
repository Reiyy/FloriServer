from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import Any

from app.core.errors import AppError


ADMIN_SESSION_COOKIE_NAME = "flori_admin_session"
ADMIN_SESSION_TTL_SECONDS = 7 * 24 * 3600
MAX_FAILED_ATTEMPTS = 8
FAILURE_WINDOW_SECONDS = 60
LOCKOUT_SECONDS = 60


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64u_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + padding).encode("ascii"))


class AdminAuthManager:
    """Stateless HMAC-signed session manager with password-change invalidation and rate limiting."""

    def __init__(
        self,
        *,
        password: str,
        secret_hex: str,
        ttl_seconds: int = ADMIN_SESSION_TTL_SECONDS,
    ) -> None:
        self._password_bytes = password.encode("utf-8")
        self._pwd_fp = hashlib.sha256(b"flori-admin-fp:" + self._password_bytes).hexdigest()[:16]
        secret_bytes = bytes.fromhex(secret_hex)
        self._signing_key = hashlib.sha256(secret_bytes + b":" + self._password_bytes).digest()
        self._ttl_seconds = max(60, int(ttl_seconds))

        self._lock = threading.Lock()
        self._revoked_jtis: dict[str, float] = {}
        self._failed_attempts: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}

    def verify_password(self, candidate: str) -> bool:
        if not candidate:
            return False
        return secrets.compare_digest(candidate.encode("utf-8"), self._password_bytes)

    def login(self, candidate: str, *, client_ip: str = "unknown") -> str:
        now = time.monotonic()
        ip_key = client_ip or "unknown"

        with self._lock:
            locked_until = self._locked_until.get(ip_key, 0.0)
            if locked_until > now:
                remaining = max(1, int(locked_until - now + 0.999))
                raise AppError(f"密码错误次数过多，请 {remaining} 秒后再试", status_code=429)

        if not self.verify_password(candidate):
            with self._lock:
                recent = [t for t in self._failed_attempts.get(ip_key, []) if now - t <= FAILURE_WINDOW_SECONDS]
                recent.append(now)
                if len(recent) >= MAX_FAILED_ATTEMPTS:
                    self._failed_attempts.pop(ip_key, None)
                    self._locked_until[ip_key] = now + LOCKOUT_SECONDS
                else:
                    self._failed_attempts[ip_key] = recent
            raise AppError("密码错误，请检查启动配置文件中的 admin_password", status_code=401)

        with self._lock:
            self._failed_attempts.pop(ip_key, None)
            self._locked_until.pop(ip_key, None)

        return self.issue_token()

    def issue_token(self) -> str:
        now_ts = int(time.time())
        payload = {
            "iat": now_ts,
            "exp": now_ts + self._ttl_seconds,
            "fp": self._pwd_fp,
            "jti": secrets.token_hex(8),
        }
        payload_b64 = _b64u_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        sig = hmac.new(self._signing_key, payload_b64.encode("ascii"), hashlib.sha256).digest()
        return f"{payload_b64}.{_b64u_encode(sig)}"

    def _decode_verified_payload(self, token: str | None) -> dict[str, Any] | None:
        if not token or "." not in token:
            return None
        parts = token.strip().split(".")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            return None
        payload_b64, sig_b64 = parts
        expected_sig = _b64u_encode(
            hmac.new(self._signing_key, payload_b64.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig_b64, expected_sig):
            return None

        try:
            parsed = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(parsed, dict):
            return None

        exp = parsed.get("exp")
        fp = str(parsed.get("fp") or "")
        jti = str(parsed.get("jti") or "")
        if not isinstance(exp, (int, float)) or time.time() >= float(exp):
            return None
        if not jti or not secrets.compare_digest(fp, self._pwd_fp):
            return None
        return parsed

    def verify_token(self, token: str | None) -> bool:
        payload = self._decode_verified_payload(token)
        if payload is None:
            return False
        jti = str(payload["jti"])
        now_ts = time.time()
        with self._lock:
            self._prune_revoked_locked(now_ts)
            if jti in self._revoked_jtis:
                return False
        return True

    def revoke_token(self, token: str | None) -> None:
        payload = self._decode_verified_payload(token)
        if payload is None:
            return
        jti = str(payload["jti"])
        exp = float(payload["exp"])
        with self._lock:
            self._prune_revoked_locked(time.time())
            self._revoked_jtis[jti] = exp

    def _prune_revoked_locked(self, now_ts: float) -> None:
        expired = [k for k, exp_ts in self._revoked_jtis.items() if exp_ts <= now_ts]
        for k in expired:
            self._revoked_jtis.pop(k, None)
