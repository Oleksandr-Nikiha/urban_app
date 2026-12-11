"""
Приймач звітів Content-Security-Policy (аудит №15).

Caddy віддає фронтендам CSP з `report-uri` / `report-to`, і браузер надсилає
сюди кожне порушення політики. Поки політика в режимі «лише звіт», за цими
логами видно, що саме зламалося б при ввімкненні блокування.

Ендпоінт публічний і без авторизації, тож:
- тіло читаємо з жорсткою межею розміру, некоректні дані мовчки відкидаємо;
- окремий ліміт запитів на IP: звіти не з'їдають загальну квоту користувача,
  а сторонній не засмітить логи;
- у лог пишемо лише кілька коротких полів, без query-рядків і керівних символів;
- відповідь завжди 204: браузеру з нею нічого робити.
"""

import json
import logging
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response, status

from src.middleware.rate_limiter import within_quota

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Security"])

MAX_BODY_BYTES = 16 * 1024
MAX_REPORTS_PER_REQUEST = 20
MAX_FIELD_LENGTH = 200
REPORTS_PER_WINDOW = 30
WINDOW_SECONDS = 60


async def _read_limited_body(request: Request) -> bytes | None:
    """Тіло запиту або None, якщо воно більше за MAX_BODY_BYTES."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        return None
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _clean(value: Any) -> str:
    """Короткий рядок без керівних символів (захист логів від підробки рядків)."""
    if value is None:
        return "-"
    text = str(value)
    text = "".join(ch if ch.isprintable() else "?" for ch in text)
    if len(text) > MAX_FIELD_LENGTH:
        text = text[:MAX_FIELD_LENGTH] + "…"
    return text or "-"


def _strip_url(value: Any) -> str:
    """URL без query та фрагмента: у них можуть бути токени чи дані входу."""
    if not isinstance(value, str) or not value:
        return _clean(value)
    if "://" not in value:
        # Ключові слова на зразок inline, eval, data, blob
        return _clean(value)
    try:
        parts = urlsplit(value)
    except ValueError:
        return "-"
    return _clean(f"{parts.scheme}://{parts.netloc}{parts.path}")


def _path_only(value: Any) -> str:
    """Лише шлях сторінки: query-рядок може містити токен відстеження замовлення."""
    if not isinstance(value, str):
        return _clean(value)
    try:
        return _clean(urlsplit(value).path)
    except ValueError:
        return "-"


def _iter_violations(payload: Any) -> Iterator[dict[str, Any]]:
    """Нормалізує обидва формати звітів до одного словника."""
    if isinstance(payload, dict) and isinstance(payload.get("csp-report"), dict):
        # Старий формат report-uri (application/csp-report)
        report = payload["csp-report"]
        yield {
            "disposition": report.get("disposition"),
            "directive": report.get("effective-directive") or report.get("violated-directive"),
            "blocked": report.get("blocked-uri"),
            "document": report.get("document-uri"),
            "source": report.get("source-file"),
            "line": report.get("line-number"),
            "sample": report.get("script-sample"),
        }
        return

    if isinstance(payload, list):
        # Reporting API (report-to, application/reports+json)
        for item in payload[:MAX_REPORTS_PER_REQUEST]:
            if not isinstance(item, dict) or item.get("type") != "csp-violation":
                continue
            body = item.get("body")
            if not isinstance(body, dict):
                continue
            yield {
                "disposition": body.get("disposition"),
                "directive": body.get("effectiveDirective"),
                "blocked": body.get("blockedURL"),
                "document": body.get("documentURL") or item.get("url"),
                "source": body.get("sourceFile"),
                "line": body.get("lineNumber"),
                "sample": body.get("sample"),
            }


@router.post("/csp-report", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def receive_csp_report(request: Request) -> Response:
    """Приймає звіт про порушення CSP від браузера і пише його в лог."""
    no_content = Response(status_code=status.HTTP_204_NO_CONTENT)

    if not await within_quota(request, "csp", REPORTS_PER_WINDOW, WINDOW_SECONDS):
        return no_content

    body = await _read_limited_body(request)
    if not body:
        return no_content

    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return no_content

    for violation in _iter_violations(payload):
        logger.warning(
            "CSP %s: %s заблоковано %s на сторінці %s (джерело %s:%s, фрагмент %s)",
            _clean(violation["disposition"]),
            _clean(violation["directive"]),
            _strip_url(violation["blocked"]),
            _path_only(violation["document"]),
            _strip_url(violation["source"]),
            _clean(violation["line"]),
            _clean(violation["sample"]),
        )

    return no_content
