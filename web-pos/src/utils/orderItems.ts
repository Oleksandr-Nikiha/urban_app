import type { CartItem, PosOrderItemPayload } from "../types";

/** Позиції чека у вигляді, який приймає API (нове замовлення і дозамовлення). */
export function toOrderItems(items: CartItem[]): PosOrderItemPayload[] {
  return items.map((it) => ({
    variant_id: it.variant_id,
    qty: it.qty,
    option_variant_ids: it.options.flatMap((o) => Array(o.qty || 1).fill(o.variant_id)),
    comment: it.comment,
  }));
}
