import type { CartItem, CartItemOption, Product, ProductVariant } from "../types";

/**
 * Рядок чека зі страви: ключ `cart_id` (варіант + опції + коментар) і ціна одиниці
 * з урахуванням безкоштовної квоти опцій кожної групи.
 */
export function buildCartItem(
  product: Product,
  variant: ProductVariant,
  options: CartItemOption[],
  qty: number,
  comment?: string
): CartItem {
  const optIdsKey = options
    .map((o) => `${o.option_item_id}x${o.qty || 1}`)
    .sort()
    .join("-");
  const cartId = `${variant.id}_${optIdsKey}_${comment || ""}`;

  // Options cost with free_count per option group
  let extraOptionsCost = 0;
  for (const group of product.option_groups || []) {
    const chosenInGroup = options.filter((o) => o.group_id === group.group_id);
    const deltas: number[] = [];
    for (const o of chosenInGroup) {
      for (let i = 0; i < (o.qty || 1); i++) {
        deltas.push(o.price);
      }
    }
    deltas.sort((a, b) => b - a);
    const charged = deltas.slice(group.free_count);
    extraOptionsCost += charged.reduce((sum, d) => sum + d, 0);
  }
  const unitPrice = variant.price + extraOptionsCost;

  return {
    cart_id: cartId,
    product_id: product.id,
    product_name: product.name,
    image_url: product.image_url,
    variant_id: variant.id,
    variant_label: variant.label,
    unit_price: unitPrice,
    qty,
    options,
    comment,
  };
}

/** Додає рядок у чек: та сама страва з тими самими опціями лише збільшує кількість. */
export function addOrMergeCartItem(prev: CartItem[], item: CartItem): CartItem[] {
  const existing = prev.find((it) => it.cart_id === item.cart_id);
  if (existing) {
    return prev.map((it) =>
      it.cart_id === item.cart_id ? { ...it, qty: it.qty + item.qty } : it
    );
  }
  return [...prev, item];
}
