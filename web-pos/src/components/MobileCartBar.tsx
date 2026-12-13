interface MobileCartBarProps {
  cartTotalCount: number;
  cartTotalSum: number;
  appendingOrderId: number | null;
  onOpenCart: () => void;
}

/** Смужка чека внизу меню на телефоні: тап відкриває чек замість меню. */
export function MobileCartBar({
  cartTotalCount,
  cartTotalSum,
  appendingOrderId,
  onOpenCart,
}: MobileCartBarProps) {
  return (
    <div className="lg:hidden pt-2 shrink-0 pb-[calc(1.5rem+env(safe-area-inset-bottom,20px))]">
      <button
        type="button"
        onClick={onOpenCart}
        className={`w-full py-3.5 px-5 rounded-2xl font-extrabold text-sm shadow-xl flex items-center justify-between cursor-pointer transition-all active:scale-98 ${
          cartTotalCount > 0
            ? "bg-amber-500 hover:bg-amber-400 text-black shadow-amber-500/20"
            : "bg-[#1A1F2B] text-zinc-400 border border-white/5"
        }`}
      >
        <div className="flex items-center space-x-2">
          <span className="text-base">{appendingOrderId ? "➕" : "🛒"}</span>
          <span>
            {appendingOrderId
              ? `Дозамовлення #${appendingOrderId} (${cartTotalCount})`
              : cartTotalCount > 0
              ? `Чек (${cartTotalCount} ${cartTotalCount === 1 ? "страва" : "страви"})`
              : "Чек порожній"}
          </span>
        </div>
        <div className="flex items-center space-x-1.5">
          <span className="text-base font-bold">
            {cartTotalSum} ₴
          </span>
          <span>➔</span>
        </div>
      </button>
    </div>
  );
}
