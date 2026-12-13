import html

from src.schemas.admin import AdminOrderDetailOut


def build_client_update_text(order: AdminOrderDetailOut) -> str:
    """HTML-повідомлення клієнту з актуальним складом, часом і сумою замовлення."""
    items_text_list = []
    for g in order.groups:
        for it in g.items:
            opts_str = ""
            if it.options:
                opts = ", ".join(
                    f"{html.escape(o.option_name)}" + (f" ×{o.qty}" if o.qty > 1 else "")
                    for o in it.options
                )
                opts_str = f"\n   <i>↳ {opts}</i>"
            p_name = html.escape(it.product_name)
            v_label = html.escape(it.variant_label)
            items_text_list.append(
                f"• <b>{p_name}</b> ({v_label}) × {it.qty} — {it.subtotal:.2f} ₴{opts_str}"
            )
    items_block = "\n".join(items_text_list)

    time_line = f"⏰ <b>Бажаний час:</b> {order.scheduled_time}\n" if order.scheduled_time else ""

    text = (
        f"📝 <b>Оновлення замовлення #{order.id}</b>\n\n"
        f"Менеджер оновив деталі вашого замовлення:\n"
        f"{time_line}"
        f"📋 <b>Позиції:</b>\n{items_block}\n\n"
        f"💵 <b>Разом до сплати: {order.total_price:.2f} ₴</b>"
    )
    return text
