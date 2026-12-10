import html
import logging
from typing import Any

from src.db.connection import get_pool
from src.services.telegram_client import (
    edit_telegram_reply_markup,
    send_telegram_message,
    send_telegram_message_id,
)

logger = logging.getLogger(__name__)


class OrderNotifier:
    """Сервіс формування та відправки сповіщень про замовлення."""

    @staticmethod
    def build_manager_notification(
        order_id: int, order_data: dict[str, Any], settings: Any
    ) -> tuple[str, dict[str, Any]]:
        """
        Формує HTML-текст сповіщення та inline-клавіатуру для чату менеджерів.
        Включає бейдж верифікації контакту, посилання на профіль tg:// та посилання на веб-панель.
        """
        items_text_list = []
        for item in order_data["items"]:
            opts_str = ""
            if item.get("options"):
                opts = ", ".join(
                    f"{html.escape(str(o['name']))}" + (f" ×{o['qty']}" if o["qty"] > 1 else "")
                    for o in item["options"]
                )
                opts_str = f"\n   <i>↳ {opts}</i>"
            p_name = html.escape(str(item["product_name"]))
            v_label = html.escape(str(item["variant_label"]))
            items_text_list.append(
                f"• <b>{p_name}</b> ({v_label}) × {item['qty']} — "
                f"{item['subtotal']:.2f} ₴{opts_str}"
            )
        items_block = "\n".join(items_text_list)

        loc_name = html.escape(str(order_data["location_name"]))
        c_name = html.escape(str(order_data["contact_name"]))
        c_phone = html.escape(str(order_data["contact_phone"]))

        fulfillment_label = (
            f"🛵 Доставка: <code>{html.escape(str(order_data['delivery_address'] or ''))}</code>"
            if order_data["fulfillment_type"] == "delivery"
            else "🛍️ Самовивіз"
        )
        scheduled_time = order_data.get("scheduled_time")
        time_label = (
            f"⏰ <b>Час:</b> На {html.escape(str(scheduled_time))}"
            if scheduled_time
            else "⏰ <b>Час:</b> Якнайшвидше"
        )

        payment_method = order_data["payment_method"]
        if payment_method == "cash":
            payment_label = "💵 Готівка"
        elif payment_method == "card":
            payment_label = "💳 Картка (термінал)"
        elif payment_method == "qr":
            payment_label = "📱 QR-код (у чеку, при доставці)"
        else:
            payment_label = html.escape(str(payment_method))

        comment_line = (
            f"\n💬 <b>Коментар:</b> {html.escape(str(order_data['comment']))}"
            if order_data.get("comment")
            else ""
        )
        user_note = order_data.get("admin_note")
        user_note_line = (
            f"\n⚠️ <b>Примітка про клієнта:</b> {html.escape(str(user_note))}" if user_note else ""
        )

        tg_id = order_data.get("telegram_id")
        is_phone_verified = order_data.get("is_phone_verified", False)
        phone_badge = (
            "✅ Телефон верифіковано в TG"
            if is_phone_verified
            else (
                "⚠️ <b>НЕ ВЕРИФІКОВАНО!</b> "
                "Перед приготуванням зателефонуйте для усного підтвердження!"
            )
        )
        user_tg_line = (
            f'\n📱 <b>Telegram ID:</b> <code>{tg_id}</code> (<a href="tg://user?id={tg_id}">Профіль</a>)\n'
            f"🔒 <b>Верифікація контакту:</b> {phone_badge}"
            if tg_id
            else ""
        )

        bot_username = (
            getattr(settings, "bot_username", "urban_bites_tst_bot") or "urban_bites_tst_bot"
        )
        mini_app_url = getattr(settings, "mini_app_url", "") or "https://nikiga-ax.duckdns.org"
        app_link = f"https://t.me/{bot_username}?startapp=order_{order_id}"
        web_admin_link = f"{mini_app_url.rstrip('/')}/admin?order_id={order_id}"

        bonus_spent = int(order_data.get("bonus_spent") or 0)
        bonus_line = (
            f"\n🎁 <b>Списано бонусів:</b> -{bonus_spent} ₴"
            if bonus_spent > 0
            else ""
        )

        text = (
            f"📦 <b>Нове замовлення #{order_id}</b>\n"
            f"📍 <b>Заклад:</b> {loc_name}\n"
            f"👤 <b>Клієнт:</b> {c_name} ({c_phone}){user_tg_line}{user_note_line}\n"
            f"{fulfillment_label}\n"
            f"{time_label}\n"
            f"💰 <b>Оплата:</b> {payment_label}"
            f"{bonus_line}"
            f"{comment_line}\n\n"
            f"📋 <b>Страви:</b>\n{items_block}\n\n"
            f"💵 <b>Разом до сплати: {order_data['total_price']:.2f} ₴</b>\n\n"
            f'🔗 <a href="{app_link}">Відкрити у додатку</a> | '
            f'<a href="{web_admin_link}">Веб-панель</a>'
        )

        reply_markup = {
            "inline_keyboard": [
                [
                    {
                        "text": "✅ Підтвердити",
                        "callback_data": f"order:confirm:{order_id}",
                    },
                    {
                        "text": "❌ Відхилити",
                        "callback_data": f"order:reject:{order_id}",
                    },
                ],
                [
                    {
                        "text": "⏱ Змінити час",
                        "callback_data": f"order:time_menu:{order_id}",
                    }
                ],
                [
                    {
                        "text": "✏️ Редагувати замовлення",
                        "url": app_link,
                    }
                ],
            ]
        }

        return text, reply_markup

    @classmethod
    async def send_manager_notification(
        cls, order_id: int, order_data: dict[str, Any], settings: Any
    ) -> bool:
        """
        Асинхронно відправляє сповіщення про замовлення у чат менеджерів
        і запам'ятовує message_id, щоб надалі синхронізувати кнопки зі статусом.
        """
        if not getattr(settings, "manager_chat_id", None):
            return False

        text, reply_markup = cls.build_manager_notification(order_id, order_data, settings)
        message_id = await send_telegram_message_id(
            bot_token=settings.bot_token,
            chat_id=settings.manager_chat_id,
            text=text,
            parse_mode="HTML",
            reply_markup=reply_markup,
        )
        if message_id is None:
            return False

        try:
            async with get_pool().acquire() as conn:
                await conn.execute(
                    "UPDATE orders SET manager_chat_id = $1, manager_message_id = $2 WHERE id = $3",
                    int(settings.manager_chat_id),
                    message_id,
                    order_id,
                )
        except Exception as exc:
            logger.warning(
                "Не вдалося зберегти message_id сповіщення для замовлення #%s: %s", order_id, exc
            )
        return True

    @staticmethod
    def build_status_keyboard(
        order_id: int, status: str, fulfillment_type: str, settings: Any
    ) -> dict[str, Any]:
        """
        Inline-клавіатура повідомлення в групі менеджерів для заданого статусу.
        Дзеркалить bot/src/keyboards/orders.py::build_order_keyboard (callback_data однакові).
        """
        bot_username = (
            getattr(settings, "bot_username", "urban_bites_tst_bot") or "urban_bites_tst_bot"
        )
        app_link = f"https://t.me/{bot_username}?startapp=order_{order_id}"

        def cb(text: str, data: str) -> dict[str, str]:
            return {"text": text, "callback_data": data}

        def st(text: str, new_status: str) -> dict[str, str]:
            return cb(text, f"order:status:{order_id}:{new_status}")

        time_btn = cb("⏱ Змінити час", f"order:time_menu:{order_id}")
        other_btn = cb("🔄 Інший статус", f"order:status_menu:{order_id}")
        edit_btn = {"text": "✏️ Редагувати замовлення", "url": app_link}
        cancel_btn = st("🚫 Скасувати", "cancelled")

        if status == "pending_moderation":
            rows = [
                [st("✅ Підтвердити", "confirmed"), st("❌ Відхилити", "rejected")],
                [time_btn],
                [edit_btn],
            ]
        elif status == "confirmed":
            rows = [
                [st("👨‍🍳 Почати готувати", "in_progress")],
                [time_btn, cancel_btn],
                [edit_btn, other_btn],
            ]
        elif status in ("in_progress", "cooking"):
            if fulfillment_type == "delivery":
                first = st("🛵 Передати кур'єру (В дорозі)", "on_the_way")
            else:
                first = st("🛍️ Готово до видачі", "ready")
            rows = [[first], [time_btn, cancel_btn], [edit_btn, other_btn]]
        elif status in ("ready", "ready_for_pickup"):
            rows = [
                [st("🏁 Замовлення видано (Виконано)", "completed")],
                [time_btn, other_btn],
                [edit_btn],
            ]
        elif status in ("on_the_way", "delivering"):
            rows = [
                [st("🏁 Доставлено кур'єром (Виконано)", "completed")],
                [time_btn, other_btn],
                [edit_btn],
            ]
        else:
            # Фінальні статуси: completed, rejected, cancelled
            rows = [[{"text": "✏️ Переглянути в додатку", "url": app_link}]]
        return {"inline_keyboard": rows}

    @classmethod
    async def sync_manager_message(cls, order_id: int, status: str, settings: Any) -> bool:
        """
        Оновлює кнопки в групі менеджерів під поточний статус замовлення.
        Викликається після зміни статусу з адмін-панелі, де сам бот не натискали.
        """
        if not getattr(settings, "bot_token", None):
            return False
        try:
            async with get_pool().acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT manager_chat_id, manager_message_id, fulfillment_type
                    FROM orders WHERE id = $1
                    """,
                    order_id,
                )
        except Exception as exc:
            logger.warning("Не вдалося прочитати message_id замовлення #%s: %s", order_id, exc)
            return False
        if not row or not row["manager_chat_id"] or not row["manager_message_id"]:
            return False  # повідомлення не надсилалось (старе замовлення або чат вимкнено)

        keyboard = cls.build_status_keyboard(
            order_id, status, row["fulfillment_type"], settings
        )
        return await edit_telegram_reply_markup(
            settings.bot_token,
            row["manager_chat_id"],
            row["manager_message_id"],
            keyboard,
        )

    @staticmethod
    def build_customer_notification(
        order_id: int, order_data: dict[str, Any], settings: Any
    ) -> tuple[str, dict[str, Any] | None]:
        """
        Формує повідомлення для клієнта «Ваше замовлення сформовано» та деталі замовлення.
        """
        items_text_list = []
        for item in order_data.get("items", []):
            opts_str = ""
            if item.get("options"):
                opts = ", ".join(
                    f"{html.escape(str(o['name']))}" + (f" ×{o['qty']}" if o["qty"] > 1 else "")
                    for o in item["options"]
                )
                opts_str = f"\n   <i>↳ {opts}</i>"
            p_name = html.escape(str(item["product_name"]))
            v_label = html.escape(str(item["variant_label"]))
            items_text_list.append(
                f"• <b>{p_name}</b> ({v_label}) × {item['qty']} — "
                f"{item['subtotal']:.2f} ₴{opts_str}"
            )
        items_block = "\n".join(items_text_list)

        loc_name = html.escape(str(order_data.get("location_name", "Заклад")))
        addr_clean = html.escape(str(order_data.get("delivery_address") or ""))
        fulfillment_label = (
            f"🛵 <b>Доставка:</b> <code>{addr_clean}</code>"
            if order_data.get("fulfillment_type") == "delivery"
            else "🛍️ <b>Самовивіз</b>"
        )
        scheduled_time = order_data.get("scheduled_time")
        time_label = (
            f"⏰ <b>Час:</b> На {html.escape(str(scheduled_time))}"
            if scheduled_time
            else "⏰ <b>Час:</b> Якнайшвидше"
        )

        payment_method = order_data.get("payment_method")
        if payment_method == "cash":
            payment_label = "💵 Готівка"
        elif payment_method == "card":
            payment_label = "💳 Картка при отриманні"
        elif payment_method == "qr":
            payment_label = "📱 QR-код"
        else:
            payment_label = html.escape(str(payment_method or "Оплата при отриманні"))

        comment_line = (
            f"\n💬 <b>Коментар:</b> {html.escape(str(order_data['comment']))}"
            if order_data.get("comment")
            else ""
        )

        bot_username = (
            getattr(settings, "bot_username", "urban_bites_tst_bot") or "urban_bites_tst_bot"
        )
        app_link = f"https://t.me/{bot_username}?startapp=order_{order_id}"

        text = (
            f"🎉 <b>Ваше замовлення сформовано!</b>\n\n"
            f"📦 <b>Замовлення #{order_id}</b>\n"
            f"📍 <b>Заклад:</b> {loc_name}\n"
            f"{fulfillment_label}\n"
            f"{time_label}\n"
            f"💰 <b>Оплата:</b> {payment_label}"
            f"{comment_line}\n\n"
            f"📋 <b>Склад замовлення:</b>\n{items_block}\n\n"
            f"💵 <b>Разом до сплати: {order_data.get('total_price', 0):.2f} ₴</b>\n\n"
            f"<i>Ми вже готуємо ваше замовлення! Повідомимо, щойно статус зміниться.</i>"
        )

        reply_markup = {
            "inline_keyboard": [
                [
                    {
                        "text": "🔍 Відстежити замовлення",
                        "url": app_link,
                    }
                ]
            ]
        }
        return text, reply_markup

    @classmethod
    async def send_customer_notification(
        cls,
        order_id: int,
        order_data: dict[str, Any],
        settings: Any,
        customer_telegram_id: int | None = None,
    ) -> bool:
        """Асинхронно відправляє клієнту підтвердження про формування замовлення в Telegram."""
        tg_id = customer_telegram_id or order_data.get("telegram_id")
        if not tg_id or not getattr(settings, "bot_token", None):
            return False

        text, reply_markup = cls.build_customer_notification(order_id, order_data, settings)
        return await send_telegram_message(
            bot_token=settings.bot_token,
            chat_id=tg_id,
            text=text,
            parse_mode="HTML",
            reply_markup=reply_markup,
        )
