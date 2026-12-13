"""Відповідність статусу замовлення статусу його групи."""

# Статус замовлення → статус його групи. Група має вужчий набір (CHECK order_groups_status_check),
# тому сирий статус замовлення («in_progress», «completed») у групу писати не можна.
GROUP_STATUS_MAP = {
    "pending_moderation": "pending",
    "confirmed": "accepted",
    "in_progress": "cooking",
    "cooking": "cooking",
    "ready": "ready",
    "ready_for_pickup": "ready",
    "on_the_way": "ready",
    "delivering": "ready",
    "completed": "ready",
    "rejected": "cancelled",
    "cancelled": "cancelled",
}
