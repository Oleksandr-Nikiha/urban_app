import type { AdminUser } from "@/api/types";
import type { BonusPanelState } from "./useBonusPanel";
import { UserBonusHistoryList } from "./UserBonusHistoryList";

interface UserBonusPanelProps {
  user: AdminUser;
  isUpdating: boolean;
  bonus: BonusPanelState;
}

/** Панель керування бонусами клієнта: нарахувати, списати, встановити баланс, історія операцій. */
export function UserBonusPanel({ user, isUpdating, bonus }: UserBonusPanelProps) {
  const {
    setShowBonusModal,
    bonusAmount,
    setBonusAmount,
    bonusReason,
    setBonusReason,
    showBonusHistory,
    setShowBonusHistory,
    handleAddBonuses,
    handleDeductBonuses,
    handleSetBalance,
  } = bonus;

  return (
    <div
      className="mt-3 border pt-3 space-y-3 rounded-xl p-3"
      style={{
        borderColor: "color-mix(in srgb, #f59e0b 35%, var(--app-border))",
        background: "color-mix(in srgb, #f59e0b 6%, var(--app-surface-2))",
      }}
    >
      <div className="flex items-center justify-between text-xs font-bold text-amber-500">
        <span className="flex items-center gap-1.5">
          <span>✨</span>
          <span>
            Керування бонусами (баланс: <span className="font-mono text-sm underline">{user.bonus_balance ?? 0}</span> б.)
          </span>
        </span>
        <button
          type="button"
          onClick={() => setShowBonusModal(false)}
          className="text-[11px] opacity-60 hover:opacity-100 cursor-pointer"
        >
          ✕ Закрити
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
        <div className="sm:col-span-1">
          <label className="block text-[10px] font-semibold opacity-70 mb-1">
            Кількість балів:
          </label>
          <input
            type="number"
            min="0"
            placeholder="Наприклад: 50"
            value={bonusAmount}
            onChange={(e) => setBonusAmount(e.target.value)}
            className="w-full rounded-xl p-2.5 text-xs font-mono font-bold outline-none border border-transparent focus:border-amber-500"
            style={{ background: "var(--app-surface)" }}
          />
        </div>
        <div className="sm:col-span-2">
          <label className="block text-[10px] font-semibold opacity-70 mb-1">
            Причина (опціонально):
          </label>
          <input
            type="text"
            placeholder="Наприклад: Подарунок, компенсація, акція"
            value={bonusReason}
            onChange={(e) => setBonusReason(e.target.value)}
            className="w-full rounded-xl p-2.5 text-xs outline-none border border-transparent focus:border-amber-500"
            style={{ background: "var(--app-surface)" }}
          />
        </div>
      </div>

      {/* Кнопки: + Кількість, - Кількість, Встановити */}
      <div className="grid grid-cols-3 gap-2 pt-1">
        <button
          type="button"
          disabled={isUpdating || !bonusAmount || Number(bonusAmount) <= 0}
          onClick={handleAddBonuses}
          className="app-press flex items-center justify-center gap-1.5 rounded-xl py-2 px-2 text-xs font-bold transition disabled:opacity-40 cursor-pointer"
          style={{
            background: "color-mix(in srgb, #10b981 18%, var(--app-surface))",
            color: "#10b981",
            border: "1px solid color-mix(in srgb, #10b981 40%, transparent)",
          }}
          title="Додати вказану кількість балів до поточного балансу"
        >
          <span className="text-sm font-bold">➕</span>
          <span>+ {bonusAmount ? Number(bonusAmount) : ""}</span>
        </button>

        <button
          type="button"
          disabled={isUpdating || !bonusAmount || Number(bonusAmount) <= 0}
          onClick={handleDeductBonuses}
          className="app-press flex items-center justify-center gap-1.5 rounded-xl py-2 px-2 text-xs font-bold transition disabled:opacity-40 cursor-pointer"
          style={{
            background: "color-mix(in srgb, #ef4444 18%, var(--app-surface))",
            color: "#ef4444",
            border: "1px solid color-mix(in srgb, #ef4444 40%, transparent)",
          }}
          title="Списати вказану кількість балів з поточного балансу"
        >
          <span className="text-sm font-bold">➖</span>
          <span>- {bonusAmount ? Number(bonusAmount) : ""}</span>
        </button>

        <button
          type="button"
          disabled={isUpdating || bonusAmount === "" || isNaN(Number(bonusAmount)) || Number(bonusAmount) < 0}
          onClick={handleSetBalance}
          className="app-press flex items-center justify-center gap-1.5 rounded-xl py-2 px-2 text-xs font-bold transition disabled:opacity-40 cursor-pointer"
          style={{
            background: "var(--tg-theme-button-color, #D34528)",
            color: "var(--tg-theme-button-text-color, #ffffff)",
          }}
          title="Встановити точний баланс балів користувача"
        >
          <span>🎯</span>
          <span>Встановити</span>
        </button>
      </div>

      {/* Історія нарахування та списання балів користувача */}
      <div className="pt-2 border-t" style={{ borderColor: "color-mix(in srgb, #f59e0b 20%, var(--app-border))" }}>
        <button
          type="button"
          onClick={() => setShowBonusHistory(!showBonusHistory)}
          className="w-full flex items-center justify-between text-[11px] font-semibold opacity-80 hover:opacity-100 py-1 cursor-pointer"
        >
          <span className="flex items-center gap-1.5">
            <span>📜</span>
            <span>Історія операцій з балами</span>
          </span>
          <span>{showBonusHistory ? "▲ Приховати" : "▼ Переглянути історію"}</span>
        </button>

        {showBonusHistory && <UserBonusHistoryList userId={user.id} />}
      </div>
    </div>
  );
}
