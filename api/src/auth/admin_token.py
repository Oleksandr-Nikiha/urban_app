"""Підписані токени сесій (HMAC-SHA256).

Формати (усі поля — цілі числа, підпис — hex):
    v2.{telegram_id}.{version}.{expires}.{sig}   адмін-панель (X-Admin-Token)
    u2.{user_id}.{version}.{expires}.{sig}       клієнт веб-сайту (X-Auth-Token)
    s2.{staff_id}.{version}.{expires}.{sig}      POS-термінал (вхід за PIN)
    ot2.{order_id}.{expires}.{sig32}             публічне відстеження замовлення

Ключ підпису — SECRET_KEY (див. Settings.token_signing_key), а не токен бота: витік
BOT_TOKEN більше не дає підробити сесію. `version` порівнюється з
managers.token_version (v2, s2) або users.token_version (u2) — збільшення версії
в БД завершує всі видані раніше сесії. Тип токена входить у підпис, тож токен
одного типу не можна видати за інший.
"""

import hashlib
import hmac
import time
from typing import NamedTuple

ADMIN_TOKEN_DAYS = 14
USER_TOKEN_DAYS = 30
STAFF_TOKEN_DAYS = 7
TRACKING_TOKEN_DAYS = 30

_PREFIX = {"admin": "v2", "user": "u2", "staff": "s2"}
_KIND_BY_PREFIX = {prefix: kind for kind, prefix in _PREFIX.items()}


class TokenClaims(NamedTuple):
    subject_id: int
    version: int
    expires_at: int


def _sign(key: str, payload: str) -> str:
    return hmac.new(key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _signature_matches(
    payload: str, signature: str, secret_key: str, fallback_keys: list[str] | None, length: int
) -> bool:
    for key in [secret_key, *(fallback_keys or [])]:
        if key and hmac.compare_digest(_sign(key, payload)[:length], signature):
            return True
    return False


def token_kind(token: str | None) -> str | None:
    """Тип токена за префіксом: 'admin', 'user', 'staff' або None. Підпис не перевіряє."""
    if not isinstance(token, str):
        return None
    return _KIND_BY_PREFIX.get(token.split(".", 1)[0])


def _create(kind: str, subject_id: int, secret_key: str, days: float, version: int) -> str:
    expires_at = int(time.time() + days * 86400)
    payload = f"{kind}:{subject_id}:{version}:{expires_at}"
    return f"{_PREFIX[kind]}.{subject_id}.{version}.{expires_at}.{_sign(secret_key, payload)}"


def _parse(
    kind: str, token: str, secret_key: str, fallback_keys: list[str] | None
) -> TokenClaims | None:
    try:
        prefix, subject, version, expires, signature = token.split(".")
        if prefix != _PREFIX[kind]:
            return None
        claims = TokenClaims(int(subject), int(version), int(expires))
    except (AttributeError, ValueError):
        return None
    if claims.expires_at < int(time.time()):
        return None
    payload = f"{kind}:{claims.subject_id}:{claims.version}:{claims.expires_at}"
    if not _signature_matches(payload, signature, secret_key, fallback_keys, 64):
        return None
    return claims


def create_admin_token(
    telegram_id: int, secret_key: str, days: float = ADMIN_TOKEN_DAYS, version: int = 0
) -> str:
    """Токен адмін-панелі для співробітника з Telegram ID; version = managers.token_version."""
    return _create("admin", telegram_id, secret_key, days, version)


def parse_admin_token(
    token: str, secret_key: str, fallback_keys: list[str] | None = None
) -> TokenClaims | None:
    return _parse("admin", token, secret_key, fallback_keys)


def verify_admin_token(
    token: str, secret_key: str, fallback_keys: list[str] | None = None
) -> int | None:
    """telegram_id, якщо підпис і строк дії правильні (версію перевіряє auth.deps)."""
    claims = parse_admin_token(token, secret_key, fallback_keys)
    return claims.subject_id if claims else None


def create_user_token(
    user_id: int, secret_key: str, days: float = USER_TOKEN_DAYS, version: int = 0
) -> str:
    """Токен клієнта веб-сайту; version = users.token_version."""
    return _create("user", user_id, secret_key, days, version)


def parse_user_token(
    token: str, secret_key: str, fallback_keys: list[str] | None = None
) -> TokenClaims | None:
    return _parse("user", token, secret_key, fallback_keys)


def verify_user_token(
    token: str, secret_key: str, fallback_keys: list[str] | None = None
) -> int | None:
    claims = parse_user_token(token, secret_key, fallback_keys)
    return claims.subject_id if claims else None


def create_staff_token(
    staff_id: int, secret_key: str, days: float = STAFF_TOKEN_DAYS, version: int = 0
) -> str:
    """Токен POS-терміналу для managers.id; version = managers.token_version."""
    return _create("staff", staff_id, secret_key, days, version)


def parse_staff_token(
    token: str, secret_key: str, fallback_keys: list[str] | None = None
) -> TokenClaims | None:
    return _parse("staff", token, secret_key, fallback_keys)


def verify_staff_token(
    token: str, secret_key: str, fallback_keys: list[str] | None = None
) -> int | None:
    claims = parse_staff_token(token, secret_key, fallback_keys)
    return claims.subject_id if claims else None


def create_order_tracking_token(
    order_id: int, secret_key: str, days: float = TRACKING_TOKEN_DAYS
) -> str:
    """Токен публічного відстеження замовлення (ot2.*), діє `days` днів."""
    expires_at = int(time.time() + days * 86400)
    signature = _sign(secret_key, f"order_tracking:{order_id}:{expires_at}")[:32]
    return f"ot2.{order_id}.{expires_at}.{signature}"


def verify_order_tracking_token(
    order_id: int,
    token: str,
    secret_key: str,
    fallback_keys: list[str] | None = None,
) -> bool:
    """Чи дійсний токен відстеження саме для цього замовлення."""
    try:
        prefix, token_order_id, expires, signature = token.split(".")
        if prefix != "ot2" or int(token_order_id) != order_id:
            return False
        expires_at = int(expires)
    except (AttributeError, ValueError):
        return False
    if expires_at < int(time.time()):
        return False
    payload = f"order_tracking:{order_id}:{expires_at}"
    return _signature_matches(payload, signature, secret_key, fallback_keys, 32)
