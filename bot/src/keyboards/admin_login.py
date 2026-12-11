"""Картка підтвердження входу в адмін-панель (захист від фішингу сесії входу)."""

import html
from datetime import UTC, datetime

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def describe_user_agent(ua: str | None) -> str:
    """Коротко описує браузер і ОС за User-Agent (без сторонніх бібліотек)."""
    if not ua:
        return "невідомий пристрій"
    low = ua.lower()
    os_name = next(
        (
            name
            for key, name in (
                ("android", "Android"),
                ("iphone", "iPhone"),
                ("ipad", "iPad"),
                ("windows", "Windows"),
                ("mac os", "macOS"),
                ("linux", "Linux"),
            )
            if key in low
        ),
        "невідома ОС",
    )
    browser = next(
        (
            name
            for key, name in (
                ("edg/", "Edge"),
                ("opr/", "Opera"),
                ("firefox", "Firefox"),
                ("chrome", "Chrome"),
                ("safari", "Safari"),
                ("curl", "curl"),
                ("python", "скрипт (Python)"),
            )
            if key in low
        ),
        "невідомий браузер",
    )
    return f"{browser}, {os_name}"


def login_request_text(session) -> str:
    minutes_left = max(
        0, int((session["expires_at"] - datetime.now(UTC)).total_seconds() // 60)
    )
    ip = session.get("requester_ip") if hasattr(session, "get") else None
    ua = session.get("requester_ua") if hasattr(session, "get") else None
    return (
        "🔐 <b>Запит на вхід в адмін-панель</b>\n\n"
        f"💻 <b>Пристрій:</b> {html.escape(describe_user_agent(ua))}\n"
        f"🌐 <b>IP:</b> <code>{html.escape(ip or 'невідомо')}</code>\n"
        f"⏳ <b>Дійсний ще:</b> {minutes_left} хв\n\n"
        "Підтверджуйте лише вхід, який ви <b>щойно</b> самі почали на своєму комп'ютері. "
        "Якщо посилання чи код вам надіслав хтось інший — натисніть «Це не я»."
    )


def login_confirm_keyboard(session_id) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Так, це я — увійти", callback_data=f"adminlogin:ok:{session_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Це не я", callback_data=f"adminlogin:no:{session_id}"
                ),
            ]
        ]
    )
