interface BonusToggleProps {
  userBonusBalance: number;
  maxBonusDiscount: number;
  useBonuses: boolean;
  setUseBonuses: (value: boolean) => void;
  bonusDiscount: number;
}

/** Перемикач списання бонусів URBAN CLUB (показується лише авторизованому клієнту з ненульовим балансом). */
export function BonusToggle({
  userBonusBalance,
  maxBonusDiscount,
  useBonuses,
  setUseBonuses,
  bonusDiscount,
}: BonusToggleProps) {
  return (
    <div className="p-4 rounded-2xl bg-[#181B22] border border-white/10 space-y-2.5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <span className="text-xl">✨</span>
          <div>
            <div className="text-xs font-bold text-white">Бонуси URBAN CLUB</div>
            <div className="text-[11px] text-[#94A3B8]">
              Доступно:{" "}
              <strong className="text-accent font-bold">
                {userBonusBalance} ₴
              </strong>{" "}
              (до -{maxBonusDiscount} ₴ на це замовлення)
            </div>
          </div>
        </div>
        <label className="relative inline-flex items-center cursor-pointer">
          <input
            type="checkbox"
            checked={useBonuses}
            onChange={(e) => setUseBonuses(e.target.checked)}
            className="sr-only peer"
          />
          <div className="w-11 h-6 bg-[#222731] border border-white/10 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-accent"></div>
        </label>
      </div>
      {useBonuses && (
        <div className="pt-2 border-t border-white/10 flex items-center justify-between text-xs text-[#CBD5E1] font-semibold">
          <span>Списання бонусів:</span>
          <span className="text-emerald-400 font-bold">-{bonusDiscount} ₴</span>
        </div>
      )}
    </div>
  );
}
