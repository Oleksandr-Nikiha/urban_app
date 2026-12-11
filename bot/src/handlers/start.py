import contextlib
import html
import logging
import uuid
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)

from src.config import get_settings
from src.db.connection import (
    WELCOME_BONUS,
    approve_admin_session,
    get_admin_session_by_code,
    get_admin_session_by_id,
    get_manager_by_telegram_id,
    get_user_by_telegram_id,
    reject_admin_session,
    set_user_phone_verified,
)
from src.keyboards.admin_login import login_confirm_keyboard, login_request_text

logger = logging.getLogger(__name__)

router = Router(name="start")


def _open_app_keyboard(mini_app_url: str, is_en: bool = False) -> InlineKeyboardMarkup:
    """Інлайн-кнопка, що відкриває Mini App. URL обов'язково має бути HTTPS."""
    btn_text = "🍕 Open Menu" if is_en else "🍕 Відкрити меню"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=btn_text,
                    web_app=WebAppInfo(url=mini_app_url),
                )
            ]
        ]
    )



async def _process_admin_auth(message: Message, payload: str) -> bool:
    """
    Обробляє запит на підтвердження входу в адмін-панель з ПК.
    Повертає True, якщо payload розпізнано як запит авторизації.
    """
    if not message.from_user:
        return False

    clean_payload = payload.strip()
    if clean_payload.startswith("admin_"):
        clean_payload = clean_payload.removeprefix("admin_")
    elif clean_payload.startswith("login_"):
        clean_payload = clean_payload.removeprefix("login_")

    is_code = clean_payload.isdigit() and len(clean_payload) == 6
    session_uuid: uuid.UUID | None = None
    if not is_code:
        try:
            session_uuid = uuid.UUID(clean_payload)
        except ValueError:
            return False

    # Перевіряємо права персоналу до запиту сесії
    manager = await get_manager_by_telegram_id(message.from_user.id)
    if not manager:
        await message.answer(
            "⛔ <b>Доступ до адмін-панелі заборонено.</b>\n\n"
            f"Ваш акаунт Telegram (ID: <code>{message.from_user.id}</code>) не зареєстрований "
            "як активний менеджер або адміністратор закладу.\n\n"
            "Зверніться до власника або головного адміністратора для надання доступу."
        )
        return True

    session = (
        await get_admin_session_by_code(clean_payload)
        if is_code
        else await get_admin_session_by_id(session_uuid)
    )

    if not session:
        await message.answer(
            "⚠️ <b>Сесію авторизації не знайдено або термін її дії вичерпано.</b>\n\n"
            "Будь ласка, оновіть сторінку входу на комп'ютері та спробуйте ще раз."
        )
        return True

    if session["status"] == "approved":
        await message.answer(
            "ℹ️ <b>Цей вхід вже було успішно підтверджено раніше.</b>\n\n"
            "Ви вже можете користуватися адмін-панеллю на вашому комп'ютері."
        )
        return True

    if session["status"] != "pending":
        await message.answer(
            "⌛ <b>Цей запит на вхід уже неактивний.</b>\n\n"
            "Оновіть сторінку входу на комп'ютері, якщо хочете увійти."
        )
        return True

    now = datetime.now(UTC)
    if session["expires_at"] < now:
        await message.answer(
            "⌛ <b>Час дії запиту на вхід вичерпано.</b>\n\n"
            "Будь ласка, оновіть сторінку входу на комп'ютері "
            "для генерації нового посилання чи коду."
        )
        return True

    # Вхід не схвалюємо автоматично: показуємо, хто просить доступ, і чекаємо кнопки.
    # Захищає від фішингу, коли менеджеру підсовують чуже посилання чи код.
    await message.answer(
        login_request_text(session),
        reply_markup=login_confirm_keyboard(session["id"]),
    )
    return True


@router.callback_query(F.data.startswith("adminlogin:"))
async def handle_admin_login_decision(callback: CallbackQuery) -> None:
    """Рішення менеджера щодо запиту на вхід в адмінку."""
    parts = (callback.data or "").split(":", 2)
    if len(parts) != 3 or parts[1] not in ("ok", "no"):
        await callback.answer()
        return
    try:
        session_id = uuid.UUID(parts[2])
    except ValueError:
        await callback.answer("Некоректний запит", show_alert=True)
        return

    async def finish(text: str) -> None:
        if callback.message:
            with contextlib.suppress(Exception):
                await callback.message.edit_text(text, reply_markup=None)
        await callback.answer()

    manager = await get_manager_by_telegram_id(callback.from_user.id)
    if not manager:
        await finish("⛔ <b>Доступ до адмін-панелі заборонено.</b>")
        return

    session = await get_admin_session_by_id(session_id)
    if not session or session["status"] != "pending" or session["expires_at"] < datetime.now(UTC):
        await finish(
            "⌛ <b>Запит на вхід уже неактивний.</b>\n\n"
            "Оновіть сторінку входу на комп'ютері, якщо хочете увійти."
        )
        return

    if parts[1] == "no":
        await reject_admin_session(session_id)
        await finish(
            "🛡 <b>Вхід відхилено.</b>\n\n"
            "Якщо ви не запитували вхід — хтось намагався отримати доступ до адмінки. "
            "Нікому не пересилайте коди та посилання входу."
        )
        return

    if await approve_admin_session(session_id, callback.from_user.id):
        role_title = "Головний адміністратор" if manager["role"] == "admin" else "Менеджер"
        await finish(
            "✅ <b>Вхід на комп'ютері підтверджено!</b>\n\n"
            f"👤 <b>Користувач:</b> {html.escape(manager['full_name'])}\n"
            f"🔑 <b>Роль:</b> {role_title}\n\n"
            "💻 Адмін-панель у вашому браузері вже відкривається."
        )
    else:
        await finish(
            "❌ <b>Помилка підтвердження сесії.</b> Спробуйте оновити сторінку на комп'ютері."
        )


async def _prompt_phone_verification(message: Message) -> None:
    settings = get_settings()
    user = await get_user_by_telegram_id(message.from_user.id)
    if user and user.get("is_phone_verified"):
        await message.answer(
            f"✅ <b>Ваш номер телефону вже верифіковано:</b> <code>{user['phone']}</code>\n\n"
            "Ви вже можете відкрити меню та оформлювати замовлення.",
            reply_markup=_open_app_keyboard(settings.mini_app_url),
        )
        return

    kb = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text="📱 Поділитися номером телефону",
                    request_contact=True,
                )
            ]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    await message.answer(
        "📱 <b>Підтвердження номера телефону</b>\n\n"
        "Натисніть кнопку нижче, щоб поділитися номером цього Telegram-акаунта. "
        f"Після підтвердження — +{WELCOME_BONUS} вітальних бонусів {html.escape(settings.loyalty_name)} "
        "(одноразово), а на сайті з'являться історія замовлень і бонуси.",
        reply_markup=kb,
    )


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject) -> None:
    """
    Точка входу в сервіс.
    Підтримує як звичайний старт Mini App, так і deep-linking
    для входу в адмінку (start=admin_<uuid>) або верифікації телефону (start=verify_phone).
    """
    if command.args:
        handled = await _process_admin_auth(message, command.args)
        if handled:
            return
        if command.args.strip() in ("verify_phone", "verify"):
            await _prompt_phone_verification(message)
            return

    settings = get_settings()
    user = await get_user_by_telegram_id(message.from_user.id)

    lang = (message.from_user.language_code or "uk").lower()
    is_en = lang.startswith("en")

    venues = settings.brand_venue_list() or [settings.brand_name]
    venues_html = [f"<b>{html.escape(v)}</b>" for v in venues]
    venues_en = " and ".join(venues_html)
    venues_uk = " та ".join(venues_html)
    brand_html = html.escape(settings.brand_name)

    if user:
        safe_name = html.escape(user["full_name"] or "")
        if is_en:
            verified_badge = (
                "✅ Phone verified"
                if user.get("is_phone_verified")
                else "⚠️ Phone not verified (send /verify)"
            )
            text = (
                f"Welcome back, {safe_name}! 👋\n"
                f"({verified_badge})\n\n"
                f"Explore dishes from {venues_en} — your cart is waiting."
            )
        else:
            verified_badge = (
                "✅ Телефон верифіковано"
                if user.get("is_phone_verified")
                else "⚠️ Телефон не верифіковано (надішліть /verify)"
            )
            text = (
                f"Вітаємо знову, {safe_name}! 👋\n"
                f"({verified_badge})\n\n"
                f"Обирайте страви з {venues_uk} — кошик чекає."
            )
    else:
        if is_en:
            text = (
                f"Welcome to <b>{brand_html}</b>! 👋\n\n"
                f"Order food from {venues_en}.\n"
                "Open the menu to choose delivery or pickup."
            )
        else:
            text = (
                f"Вітаємо в <b>{brand_html}</b>! 👋\n\n"
                f"Тут можна замовити їжу з {venues_uk}.\n"
                "Відкрийте меню — замовляйте швидку доставку або самовивіз."
            )

    await message.answer(
        text,
        reply_markup=_open_app_keyboard(settings.mini_app_url, is_en=is_en),
    )



@router.message(Command("verify"))
@router.message(Command("phone"))
async def cmd_verify_phone(message: Message) -> None:
    """Запит на верифікацію номера телефону."""
    await _prompt_phone_verification(message)


@router.message(F.contact)
async def handle_contact(message: Message) -> None:
    """Обробка надісланого контакту для верифікації номера телефону."""
    if not message.contact or not message.from_user:
        return

    # Перевірка: контакт має належати саме тому користувачу, який його надіслав
    if message.contact.user_id != message.from_user.id:
        await message.answer(
            "⚠️ <b>Помилка верифікації!</b>\n\n"
            "Будь ласка, надішліть саме свій контакт за допомогою кнопки нижче.",
        )
        return

    raw_phone = message.contact.phone_number
    phone = raw_phone.strip()
    if not phone.startswith("+"):
        phone = f"+{phone}"

    settings = get_settings()
    try:
        welcome_bonus = await set_user_phone_verified(
            telegram_id=message.from_user.id,
            phone=phone,
            full_name=message.from_user.full_name,
        )
    except Exception:
        logger.exception("Не вдалося підтвердити номер для telegram_id=%s", message.from_user.id)
        await message.answer(
            "❌ Не вдалося зберегти номер. Будь ласка, спробуйте пізніше.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    bonus_line = (
        f"🎁 <b>+{welcome_bonus} вітальних бонусів {html.escape(settings.loyalty_name)}</b> "
        "уже на вашому рахунку (1 бонус = 1 ₴).\n\n"
        if welcome_bonus
        else ""
    )
    await message.answer(
        "✅ <b>Номер телефону підтверджено!</b>\n\n"
        f"📞 <b>Ваш номер:</b> <code>{phone}</code>\n\n"
        f"{bonus_line}"
        "Тепер на сайті та в Mini App доступні історія замовлень і бонуси. "
        "Якщо сайт відкритий в іншій вкладці — просто поверніться до неї.",
        reply_markup=ReplyKeyboardRemove(),
    )
    await message.answer(
        "🍕 Бажаєте відкрити меню?",
        reply_markup=_open_app_keyboard(settings.mini_app_url),
    )


@router.message(Command("admin"))
async def cmd_admin(message: Message, command: CommandObject) -> None:
    """Підтвердження входу за командою /admin <code>."""
    if command.args:
        handled = await _process_admin_auth(message, command.args)
        if handled:
            return

    # Якщо викликано просто /admin без параметрів
    manager = await get_manager_by_telegram_id(message.from_user.id)
    if not manager:
        await message.answer(
            "⛔ <b>Доступ заборонено.</b>\nВи не є менеджером або адміністратором закладу."
        )
        return

    await message.answer(
        "👋 Вітаємо в системі керування закладом!\n\n"
        "Щоб увійти в адмін-панель на комп'ютері:\n"
        "1. Відкрийте сторінку входу на ПК.\n"
        "2. Натисніть кнопку «Відкрити в Telegram» або відскануйте QR-код телефоном.\n"
        "3. Або просто надішліть 6-значний код з екрана ПК сюди в чат."
    )


@router.message(F.text.regexp(r"^\d{6}$"))
async def msg_admin_code(message: Message) -> None:
    """Обробка простого введення 6-значного коду авторизації адмінки."""
    if message.text:
        handled = await _process_admin_auth(message, message.text)
        if handled:
            return
