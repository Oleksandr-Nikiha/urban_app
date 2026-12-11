import hashlib
import hmac
import os
import secrets


def hash_password(password: str) -> str:
    """Хешує пароль за допомогою PBKDF2-HMAC-SHA256 з випадковою сіллю."""
    salt = os.urandom(16).hex()
    key = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    return f"{salt}:{key}"


def verify_password(password: str, hashed: str | None) -> bool:
    """Перевіряє відповідність пароля збереженому хешу."""
    if not hashed or ":" not in hashed:
        return False
    try:
        salt, key = hashed.split(":", 1)
        new_key = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
        ).hex()
        return hmac.compare_digest(key, new_key)
    except Exception:
        return False



PIN_LENGTH = 4  # екран входу POS сам відправляє PIN після четвертої цифри
_WEAK_PINS = {"0000", "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888", "9999", "1234", "4321", "1212", "2580"}


def _is_weak_pin(pin: str) -> bool:
    digits = [int(c) for c in pin]
    run_up = all(digits[i + 1] - digits[i] == 1 for i in range(len(digits) - 1))
    run_down = all(digits[i] - digits[i + 1] == 1 for i in range(len(digits) - 1))
    return pin in _WEAK_PINS or run_up or run_down or len(set(pin)) < 3


def generate_pin() -> str:
    """Випадковий 4-значний PIN без очевидних комбінацій (1111, 1234, 0000, лише дві різні цифри тощо)."""
    while True:
        pin = f"{secrets.randbelow(10 ** PIN_LENGTH):0{PIN_LENGTH}d}"
        if not _is_weak_pin(pin):
            return pin
