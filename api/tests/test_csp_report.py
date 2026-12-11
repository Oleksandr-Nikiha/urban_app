"""Тести приймача звітів Content-Security-Policy (аудит №15)."""

import json
import logging
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.main import app

LOGGER = "src.routers.csp_report"

LEGACY_REPORT = {
    "csp-report": {
        "document-uri": "https://example.com/urban-bites/app/tracking?t=ot2.secret#frag",
        "violated-directive": "script-src-elem",
        "effective-directive": "script-src-elem",
        "original-policy": "default-src 'self'",
        "disposition": "report",
        "blocked-uri": "https://evil.example/x.js?token=abc",
        "line-number": 12,
        "source-file": "https://example.com/urban-bites/app/assets/index.js?v=1",
        "script-sample": "",
        "status-code": 200,
    }
}

REPORTING_API_BATCH = [
    {
        "type": "csp-violation",
        "age": 10,
        "url": "https://example.com/urban-bites/admin/login",
        "user_agent": "Mozilla/5.0",
        "body": {
            "documentURL": "https://example.com/urban-bites/admin/login",
            "blockedURL": "eval",
            "effectiveDirective": "script-src",
            "disposition": "enforce",
            "sourceFile": "https://telegram.org/js/telegram-widget.js",
            "lineNumber": 193,
            "sample": "",
        },
    },
    {"type": "deprecation", "body": {"id": "x"}},
]


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _csp_records(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == LOGGER]


class TestCspReport:
    async def test_legacy_report_is_logged_without_query(self, client, caplog):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        res = await client.post(
            "/api/csp-report",
            content=json.dumps(LEGACY_REPORT),
            headers={"Content-Type": "application/csp-report"},
        )
        assert res.status_code == 204
        assert res.content == b""
        records = _csp_records(caplog)
        assert len(records) == 1
        message = records[0]
        assert "report" in message
        assert "script-src-elem" in message
        assert "https://evil.example/x.js" in message
        assert "/urban-bites/app/tracking" in message
        assert "/urban-bites/app/assets/index.js:12" in message
        # Query-рядки і фрагменти можуть містити токени — у лог не потрапляють
        assert "ot2.secret" not in message
        assert "token=abc" not in message
        assert "frag" not in message
        assert "v=1" not in message

    async def test_reporting_api_batch_logs_only_csp_violations(self, client, caplog):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        res = await client.post(
            "/api/csp-report",
            content=json.dumps(REPORTING_API_BATCH),
            headers={"Content-Type": "application/reports+json"},
        )
        assert res.status_code == 204
        records = _csp_records(caplog)
        assert len(records) == 1
        assert "enforce" in records[0]
        assert "script-src заблоковано eval" in records[0]
        assert "/urban-bites/admin/login" in records[0]
        assert "telegram-widget.js:193" in records[0]

    async def test_reporting_api_batch_is_capped(self, client, caplog):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        batch = [REPORTING_API_BATCH[0]] * 30
        res = await client.post("/api/csp-report", content=json.dumps(batch))
        assert res.status_code == 204
        assert len(_csp_records(caplog)) == 20

    async def test_log_injection_is_neutralized(self, client, caplog):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        report = {
            "csp-report": {
                **LEGACY_REPORT["csp-report"],
                "effective-directive": "script-src\nCRITICAL фальшивий запис",
                "script-sample": "x" * 1000,
            }
        }
        res = await client.post("/api/csp-report", content=json.dumps(report))
        assert res.status_code == 204
        records = _csp_records(caplog)
        assert len(records) == 1
        assert "\n" not in records[0]
        assert "script-src?CRITICAL" in records[0]
        assert "x" * 1000 not in records[0]

    @pytest.mark.parametrize(
        "body",
        [b"", b"not json", b"\xff\xfe", b"[1, 2, 3]", b'{"foo": "bar"}', b'"string"', b"null"],
    )
    async def test_garbage_is_ignored(self, client, caplog, body):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        res = await client.post("/api/csp-report", content=body)
        assert res.status_code == 204
        assert _csp_records(caplog) == []

    async def test_oversized_body_is_dropped(self, client, caplog):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        report = {"csp-report": {**LEGACY_REPORT["csp-report"], "script-sample": "x" * 20000}}
        res = await client.post("/api/csp-report", content=json.dumps(report))
        assert res.status_code == 204
        assert _csp_records(caplog) == []

    async def test_quota_exceeded_drops_silently(self, client, caplog):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        redis_client = AsyncMock()
        redis_client.incr.return_value = 31
        with patch("src.middleware.rate_limiter.get_redis", return_value=redis_client):
            res = await client.post("/api/csp-report", content=json.dumps(LEGACY_REPORT))
        assert res.status_code == 204
        assert _csp_records(caplog) == []
        redis_client.incr.assert_called_once()
        assert redis_client.incr.call_args.args[0].startswith("rl:csp:")

    async def test_under_quota_is_logged_and_sets_ttl(self, client, caplog):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        redis_client = AsyncMock()
        redis_client.incr.return_value = 1
        with patch("src.middleware.rate_limiter.get_redis", return_value=redis_client):
            res = await client.post("/api/csp-report", content=json.dumps(LEGACY_REPORT))
        assert res.status_code == 204
        assert len(_csp_records(caplog)) == 1
        redis_client.expire.assert_called_once()

    async def test_redis_failure_does_not_break_reporting(self, client, caplog):
        caplog.set_level(logging.WARNING, logger=LOGGER)
        redis_client = AsyncMock()
        redis_client.incr.side_effect = ConnectionError("Redis offline")
        with patch("src.middleware.rate_limiter.get_redis", return_value=redis_client):
            res = await client.post("/api/csp-report", content=json.dumps(LEGACY_REPORT))
        assert res.status_code == 204
        assert len(_csp_records(caplog)) == 1

    async def test_report_does_not_count_against_general_rate_limit(self, client):
        """Звіти CSP мають власний лічильник, а не загальний rl:{ip}."""
        redis_client = AsyncMock()
        redis_client.incr.return_value = 1
        with patch("src.middleware.rate_limiter.get_redis", return_value=redis_client):
            await client.post("/api/csp-report", content=json.dumps(LEGACY_REPORT))
        keys = [call.args[0] for call in redis_client.incr.call_args_list]
        assert keys and all(key.startswith("rl:csp:") for key in keys)
