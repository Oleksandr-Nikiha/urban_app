"""
scripts/healthcheck_alert.sh (моніторинг сайту з Telegram-сповіщеннями): вихід зі стану «працює»
у «недоступний» лише після кількох невдалих перевірок, одне сповіщення на збій, окреме про
відновлення, токен не потрапляє в аргументи процесу. curl підміняється заглушкою.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "healthcheck_alert.sh"
TOKEN = "123456:SECRET-TOKEN-VALUE"

# Заглушка curl: запити до Telegram (-K -) пише в журнал разом з тим, що прийшло в stdin
# (там токен), перевірки сайту відповідають кодом із STUB_CODE для адрес, що містять STUB_FAIL.
CURL_STUB = """#!/usr/bin/env bash
if [[ " $* " == *" -K - "* ]]; then
    cfg="$(cat)"
    flat="${*//$'\\n'/ | }"
    printf 'TELEGRAM args=[%s] stdin=[%s]\\n' "$flat" "$cfg" >> "$STUB_LOG"
    printf '%s' "${STUB_TG_CODE:-200}"
    exit 0
fi
url="${@: -1}"
printf 'GET %s\\n' "$url" >> "$STUB_LOG"
if [ -n "${STUB_FAIL:-}" ] && [[ "$url" == *"$STUB_FAIL"* ]]; then
    printf '%s' "${STUB_CODE:-502}"
else
    printf '200'
fi
"""

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="потрібен bash")


class Harness:
    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        curl = self.bin / "curl"
        curl.write_text(CURL_STUB)
        curl.chmod(0o755)
        self.log = tmp_path / "curl.log"
        self.log.touch()
        self.state = tmp_path / "state"
        self.env_file = tmp_path / ".env"
        self.env_file.write_text(
            f"BOT_TOKEN={TOKEN}\nMANAGER_CHAT_ID=-100500\n"
            "MINI_APP_URL=https://example.test/urban-bites/app\n"
        )

    def run(self, *args: str, **extra: str) -> subprocess.CompletedProcess:
        env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "HEALTHCHECK_ENV_FILE": str(self.env_file),
            "HEALTHCHECK_STATE_DIR": str(self.state),
            "STUB_LOG": str(self.log),
            **extra,
        }
        return subprocess.run(
            ["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=30, check=False
        )

    @property
    def telegram_calls(self) -> list[str]:
        return [line for line in self.log.read_text().splitlines() if line.startswith("TELEGRAM")]

    @property
    def checked_urls(self) -> list[str]:
        return [line[4:] for line in self.log.read_text().splitlines() if line.startswith("GET ")]

    def state_value(self, key: str) -> str:
        for line in (self.state / "health.state").read_text().splitlines():
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1]
        raise AssertionError(f"У стані немає {key}")


@pytest.fixture
def harness(tmp_path):
    return Harness(tmp_path)


def test_urls_are_derived_from_mini_app_url(harness):
    assert harness.run().returncode == 0
    assert harness.checked_urls == [
        "https://example.test/urban-bites/api/health/ready",
        "https://example.test/urban-bites/app/",
    ]


def test_healthy_site_is_silent(harness):
    result = harness.run()
    assert result.returncode == 0
    assert result.stdout == ""
    assert harness.telegram_calls == []
    assert harness.state_value("status") == "up"


def test_single_failure_does_not_alert(harness):
    result = harness.run(STUB_FAIL="/api/health/ready")
    assert result.returncode == 0
    assert "1/2" in result.stdout
    assert harness.telegram_calls == []
    assert harness.state_value("status") == "up"
    assert harness.state_value("fails") == "1"


def test_alert_after_threshold_is_sent_once(harness):
    for _ in range(4):
        harness.run(STUB_FAIL="/api/health/ready")
    assert len(harness.telegram_calls) == 1
    call = harness.telegram_calls[0]
    assert "chat_id=-100500" in call
    assert "недоступний" in call
    assert "/api/health/ready → HTTP 502" in call
    assert harness.state_value("status") == "down"


def test_recovery_is_announced_once(harness):
    for _ in range(2):
        harness.run(STUB_FAIL="/api/health/ready")
    harness.run()
    harness.run()
    calls = harness.telegram_calls
    assert len(calls) == 2
    assert "знову працює" in calls[1]
    assert harness.state_value("status") == "up"
    assert harness.state_value("fails") == "0"


def test_failure_of_any_url_counts(harness):
    for _ in range(2):
        harness.run(STUB_FAIL="/app/", STUB_CODE="000")
    assert len(harness.telegram_calls) == 1
    assert "HTTP 000" in harness.telegram_calls[0]


def test_failed_telegram_send_is_retried(harness):
    harness.run(STUB_FAIL="/api/health/ready")
    harness.run(STUB_FAIL="/api/health/ready", STUB_TG_CODE="500")
    assert harness.state_value("status") == "up", "Збій не можна вважати повідомленим"
    harness.run(STUB_FAIL="/api/health/ready")
    assert len(harness.telegram_calls) == 2
    assert harness.state_value("status") == "down"


def test_token_is_not_in_process_arguments(harness):
    for _ in range(2):
        harness.run(STUB_FAIL="/api/health/ready")
    call = harness.telegram_calls[0]
    args = call.split(" stdin=[")[0]
    assert TOKEN not in args
    assert TOKEN in call.split(" stdin=[")[1]


def test_alert_chat_id_overrides_manager_chat(harness):
    for _ in range(2):
        harness.run(STUB_FAIL="/api/health/ready", ALERT_CHAT_ID="42")
    assert "chat_id=42" in harness.telegram_calls[0]


def test_custom_urls_and_threshold(harness):
    harness.run(
        HEALTHCHECK_URLS="https://a.test/x https://b.test/y",
        HEALTHCHECK_FAIL_THRESHOLD="1",
        STUB_FAIL="b.test",
    )
    assert harness.checked_urls == ["https://a.test/x", "https://b.test/y"]
    assert len(harness.telegram_calls) == 1


def test_missing_token_does_not_crash(harness):
    harness.env_file.write_text("MANAGER_CHAT_ID=-1\nMINI_APP_URL=https://example.test/urban-bites/app\n")
    for _ in range(2):
        result = harness.run(STUB_FAIL="/api/health/ready")
        assert result.returncode == 0
    assert harness.telegram_calls == []
    assert "не надіслано" in result.stdout


def test_no_urls_is_a_config_error(harness):
    harness.env_file.write_text(f"BOT_TOKEN={TOKEN}\n")
    result = harness.run()
    assert result.returncode == 2
    assert "нічого перевіряти" in result.stdout


def test_test_flag_sends_a_message_without_checking_sites(harness):
    result = harness.run("--test")
    assert result.returncode == 0
    assert len(harness.telegram_calls) == 1
    assert "перевірка сповіщень" in harness.telegram_calls[0]
    assert harness.checked_urls == []
    assert not (harness.state / "health.state").exists()


def test_test_flag_reports_a_delivery_failure(harness):
    result = harness.run("--test", STUB_TG_CODE="401")
    assert result.returncode == 1
    assert "Не вдалося" in result.stdout


def test_test_flag_works_without_urls(harness):
    harness.env_file.write_text(f"BOT_TOKEN={TOKEN}\nMANAGER_CHAT_ID=-1\n")
    assert harness.run("--test").returncode == 0
