import { calculateBonusCashback, getBonusCashbackPercentLabel } from "../../utils/bonus.ts";

interface CheckoutFooterProps {
  finalPrice: number;
  totalPrice: number;
  bonusDiscount: number;
  submitting: boolean;
}

/** Низ модалки: сума до сплати, кешбек бонусами і кнопка підтвердження. */
export function CheckoutFooter({ finalPrice, totalPrice, bonusDiscount, submitting }: CheckoutFooterProps) {
  return (
    <div className="shrink-0 p-4 sm:p-5 border-t border-white/10 bg-[#181B22] flex items-center justify-between gap-4">
      <div>
        <div className="text-[11px] text-[#94A3B8]">Разом до сплати:</div>
        <div className="flex items-baseline gap-2">
          <div className="text-xl sm:text-2xl font-extrabold text-white">
            {finalPrice} ₴
          </div>
          {bonusDiscount > 0 && (
            <span className="text-xs text-[#94A3B8] line-through font-medium">
              {totalPrice} ₴
            </span>
          )}
        </div>
        {finalPrice > 50 ? (
          <div className="text-[10px] text-emerald-400 font-medium">
            + {calculateBonusCashback(finalPrice)} бонусів кешбеку (
            {getBonusCashbackPercentLabel(finalPrice)}) після виконання
          </div>
        ) : (
          <div className="text-[10px] text-[#94A3B8] font-medium">
            Бонуси нараховуються від 50 ₴
          </div>
        )}
      </div>

      <button
        type="submit"
        disabled={submitting}
        className="flex-1 max-w-xs bg-accent hover:opacity-90 disabled:opacity-50 text-on-accent py-3 sm:py-3.5 px-5 rounded-2xl font-bold text-sm sm:text-base shadow-lg shadow-accent/25 transition-all active:scale-98 cursor-pointer flex items-center justify-center gap-2"
      >
        {submitting ? (
          <>
            <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
            <span>Оформлення...</span>
          </>
        ) : (
          <span>Підтвердити замовлення</span>
        )}
      </button>
    </div>
  );
}
