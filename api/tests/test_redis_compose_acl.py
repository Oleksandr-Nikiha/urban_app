"""
ACL Redis у docker-compose (аудит №11).

Застосунок ходить у Redis під користувачем urban лише з дозволеними командами.
Якщо код почне використовувати команду, якої немає в ACL, Redis відповість NOPERM,
а rate limiter і кеш при помилці Redis мовчки пропускають запити: ліміти тихо
вимкнуться. Цей тест не дає ACL розійтися між dev і prod та втратити команди,
які вже використовує код (зокрема INCRBY/DECRBY: саме так redis-py виконує
incr() і decr()).
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILES = ["docker-compose.dev.yml", "docker-compose.yml"]

# Команди, які реально викликає код (api/src: cache, rate_limiter, order_guard,
# pos/auth, health, connect_redis) разом із службовими командами redis-py
REQUIRED_COMMANDS = {
    "get", "set", "del", "scan", "ping", "select", "info",
    "incr", "incrby", "decr", "decrby", "expire", "ttl",
    "client|setinfo",
}


def _service_block(text: str, name: str) -> str:
    match = re.search(rf"^  {name}:\n(.*?)(?=^  [a-z_-]+:\n|^[a-z]+:\n|\Z)", text, re.S | re.M)
    assert match, f"сервіс {name} не знайдено"
    return match.group(1)


def _command_items(block: str) -> list[str]:
    command = re.search(r"^    command:\n((?:      - .*\n)+)", block, re.M)
    assert command, "у redis немає command"
    return [re.sub(r"\s+#.*$", "", line.strip()[2:]).strip().strip('"') for line in command.group(1).splitlines()]


def _urban_rules(items: list[str]) -> list[str]:
    start = items.index("urban")
    end = next((i for i in range(start + 1, len(items)) if items[i] == "--user"), len(items))
    return items[start + 1 : end]


@pytest.fixture(params=COMPOSE_FILES)
def redis_items(request):
    text = (ROOT / request.param).read_text(encoding="utf-8")
    return _command_items(_service_block(text, "redis"))


def test_default_user_is_disabled(redis_items):
    i = redis_items.index("default")
    assert redis_items[i - 1] == "--user"
    assert redis_items[i + 1] == "off"


def test_urban_user_has_password_and_only_needed_commands(redis_items):
    rules = _urban_rules(redis_items)
    assert rules[0] == "on"
    assert rules[1].startswith(">") and "REDIS_PASSWORD" in rules[1]
    assert "-@all" in rules
    allowed = {r[1:] for r in rules if r.startswith("+")}
    assert allowed >= REQUIRED_COMMANDS, f"немає в ACL: {sorted(REQUIRED_COMMANDS - allowed)}"
    assert not any(r.startswith("+@") for r in rules), "категорії команд (+@…) надто широкі"
    for dangerous in ("flushall", "flushdb", "config", "keys", "shutdown", "eval", "debug"):
        assert dangerous not in allowed


def test_memory_limit_is_set(redis_items):
    assert redis_items[redis_items.index("--maxmemory") + 1] == "128mb"
    assert redis_items[redis_items.index("--maxmemory-policy") + 1] == "volatile-lru"


def test_dev_and_prod_acl_are_identical():
    rules = []
    for name in COMPOSE_FILES:
        text = (ROOT / name).read_text(encoding="utf-8")
        rules.append(_urban_rules(_command_items(_service_block(text, "redis"))))
    assert rules[0] == rules[1]


@pytest.mark.parametrize("name", COMPOSE_FILES)
def test_redis_is_isolated_and_password_is_required(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    redis_block = _service_block(text, "redis")
    assert "ports:" not in redis_block, "Redis не публікується на хост"
    assert "redis_net" in redis_block
    # api бачить Redis, решта сервісів (зокрема bot) — ні
    assert "redis_net" in _service_block(text, "api")
    assert "redis_net" not in _service_block(text, "bot")
    # пароль обов'язковий: без нього compose не стартує
    assert "REDIS_URL: redis://urban:${REDIS_PASSWORD:?" in _service_block(text, "api")
    assert re.search(r"^networks:\n(?:  #.*\n)+  redis_net:\n    internal: true", text, re.M)
