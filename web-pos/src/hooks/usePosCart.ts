import { useState } from "react";
import type { CartItem, CartItemOption, Product, ProductVariant } from "../types";
import { addOrMergeCartItem, buildCartItem } from "../utils/cart";

/** Поточний чек: рядки, кількість, видалення і підсумки. */
export function usePosCart() {
  const [cartItems, setCartItems] = useState<CartItem[]>([]);

  // Add customized item to cart
  const addToCart = (
    product: Product,
    variant: ProductVariant,
    options: CartItemOption[],
    qty: number,
    comment?: string
  ) => {
    const item = buildCartItem(product, variant, options, qty, comment);
    setCartItems((prev) => addOrMergeCartItem(prev, item));
  };

  const updateQty = (cartId: string, delta: number) => {
    setCartItems((prev) =>
      prev
        .map((it) => (it.cart_id === cartId ? { ...it, qty: it.qty + delta } : it))
        .filter((it) => it.qty > 0)
    );
  };

  const removeItem = (cartId: string) => {
    setCartItems((prev) => prev.filter((it) => it.cart_id !== cartId));
  };

  const clearItems = () => setCartItems([]);

  const totalCount = cartItems.reduce((acc, it) => acc + it.qty, 0);
  const totalSum = cartItems.reduce((acc, it) => acc + it.unit_price * it.qty, 0);

  return { cartItems, addToCart, updateQty, removeItem, clearItems, totalCount, totalSum };
}
