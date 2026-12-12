interface CheckoutBannersProps {
  isAuthenticated: boolean;
  onRequireAuth?: () => void;
  /** Попередження, що зараз доставка не працює (з getWorkingHoursInfo) */
  checkoutNotice: string | null;
  error: string | null;
  isAutofilled: boolean;
  onClearSavedData: () => void;
}

/** Інформаційні плашки над формою: запрошення увійти, графік доставки, помилка, автозаповнення. */
export function CheckoutBanners({
  isAuthenticated,
  onRequireAuth,
  checkoutNotice,
  error,
  isAutofilled,
  onClearSavedData,
}: CheckoutBannersProps) {
  return (
    <>
      {!isAuthenticated && onRequireAuth && (
        <div className="p-3.5 rounded-2xl bg-[#181B22] border border-white/10 flex items-center justify-between gap-3 text-xs text-[#CBD5E1]">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="text-base shrink-0">🎁</span>
            <span>
              Маєте акаунт?{" "}
              <span className="font-semibold text-white">
                Увійдіть для нарахування бонусів
              </span>
            </span>
          </div>
          <button
            type="button"
            onClick={onRequireAuth}
            className="shrink-0 bg-[#222731] hover:bg-[#2A313C] border border-white/10 text-white text-xs font-semibold px-3 py-1.5 rounded-xl cursor-pointer transition-colors active:scale-95"
          >
            Увійти
          </button>
        </div>
      )}

      {checkoutNotice && (
        <div className="p-4 rounded-2xl bg-amber-950/40 border border-amber-500/30 text-amber-200 text-xs sm:text-sm flex items-start gap-3">
          <span className="text-lg shrink-0">🌙</span>
          <div className="leading-relaxed font-medium">
            {checkoutNotice}
          </div>
        </div>
      )}

      {error && (
        <div className="p-3.5 rounded-2xl bg-red-950/40 border border-red-500/30 text-red-300 text-xs sm:text-sm font-medium flex items-center gap-2">
          <span>⚠️</span>
          <span>{error}</span>
        </div>
      )}

      {isAutofilled && (
        <div className="flex items-center justify-between bg-[#181B22] border border-white/10 px-3.5 py-2 rounded-xl text-xs text-[#CBD5E1]">
          <span className="flex items-center gap-1.5">
            <span>✨</span>
            <span>Ваші дані автозаповнено для швидкого замовлення</span>
          </span>
          <button
            type="button"
            onClick={onClearSavedData}
            className="text-accent hover:underline font-semibold text-[11px] cursor-pointer"
          >
            Очистити
          </button>
        </div>
      )}
    </>
  );
}
