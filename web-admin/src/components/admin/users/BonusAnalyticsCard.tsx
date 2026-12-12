import type { BonusAnalytics } from "@/api/types";

/** Аналітика бонусного фонду URBAN CLUB (для головного адміна). */
export function BonusAnalyticsCard({ bonusStats }: { bonusStats: BonusAnalytics }) {
  return (
    <div
      className="app-card rounded-2xl p-4 space-y-3"
      style={{
        background: "color-mix(in srgb, #f59e0b 8%, var(--app-surface))",
        border: "1px solid color-mix(in srgb, #f59e0b 25%, var(--app-border))",
      }}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs font-bold uppercase tracking-wider text-amber-500 flex items-center gap-1.5">
          <span>💳</span>
          <span>Аналітика URBAN CLUB</span>
        </span>
        <span className="text-[11px] opacity-70">
          Учасників з бонусами: <strong>{bonusStats.total_users_with_bonuses}</strong>
        </span>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
        <div className="p-2.5 rounded-xl bg-black/10 border border-black/5">
          <span className="text-[10px] opacity-70 block">Баланс фонду</span>
          <strong className="text-sm text-amber-400 font-extrabold">{bonusStats.total_bonus_pool} б.</strong>
        </div>
        <div className="p-2.5 rounded-xl bg-black/10 border border-black/5">
          <span className="text-[10px] opacity-70 block">Нараховано</span>
          <strong className="text-sm text-emerald-400 font-extrabold">+{bonusStats.total_bonuses_issued} б.</strong>
        </div>
        <div className="p-2.5 rounded-xl bg-black/10 border border-black/5">
          <span className="text-[10px] opacity-70 block">Списано</span>
          <strong className="text-sm text-amber-500 font-extrabold">-{bonusStats.total_bonuses_redeemed} б.</strong>
        </div>
        <div className="p-2.5 rounded-xl bg-black/10 border border-black/5">
          <span className="text-[10px] opacity-70 block">Чеків з бонусами</span>
          <strong className="text-sm text-white font-extrabold">{bonusStats.total_orders_with_cashback}</strong>
        </div>
      </div>
    </div>
  );
}
