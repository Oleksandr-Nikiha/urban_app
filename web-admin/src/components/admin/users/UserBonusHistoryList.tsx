import { useAdminUserBonusHistory } from "@/api/queries";

/** Історія нарахувань і списань балів клієнта (завантажується, лише коли її розгорнули). */
export function UserBonusHistoryList({ userId }: { userId: number }) {
  const { data: history = [], isPending } = useAdminUserBonusHistory(userId, true);

  if (isPending) {
    return <div className="text-[11px] opacity-60 py-2 text-center">Завантаження історії...</div>;
  }

  if (history.length === 0) {
    return (
      <div className="text-[11px] opacity-60 py-2 text-center">
        Історія операцій з балами відсутня
      </div>
    );
  }

  return (
    <div className="mt-2 space-y-1.5 max-h-48 overflow-y-auto pr-1">
      {history.map((tx) => (
        <div
          key={tx.id}
          className="flex items-center justify-between text-[11px] rounded-lg p-2"
          style={{ background: "var(--app-surface)" }}
        >
          <div className="min-w-0 flex-1 pr-2">
            <div className="font-medium truncate">{tx.description || "Операція з балами"}</div>
            <div className="text-[10px] opacity-60">
              {new Date(tx.created_at).toLocaleString("uk-UA", {
                day: "2-digit",
                month: "2-digit",
                hour: "2-digit",
                minute: "2-digit",
              })}
              {tx.order_id && ` • Замовлення #${tx.order_id}`}
            </div>
          </div>
          <div className="text-right shrink-0">
            <span
              className={`font-mono font-bold ${
                tx.amount > 0 ? "text-emerald-500" : "text-rose-500"
              }`}
            >
              {tx.amount > 0 ? `+${tx.amount}` : tx.amount} б.
            </span>
            <div className="text-[9px] opacity-60 font-mono">Після: {tx.balance_after} б.</div>
          </div>
        </div>
      ))}
    </div>
  );
}
