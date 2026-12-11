import { useState } from "react";
import { haptic } from "@/telegram/sdk";

/**
 * Новий PIN співробітника. Показується один раз: у БД лишається лише хеш,
 * тому після закриття вікна побачити його вже не можна (лише видати новий).
 */
export function ManagerPinModal({
  staffName,
  pin,
  onClose,
}: {
  staffName: string;
  pin: string;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    haptic("light");
    try {
      await navigator.clipboard.writeText(pin);
      setCopied(true);
    } catch {
      // Буфер обміну недоступний (наприклад, http): PIN усе одно видно на екрані
      setCopied(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 p-0 sm:p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Новий PIN співробітника"
    >
      <div
        className="app-card w-full max-w-sm rounded-t-3xl sm:rounded-2xl p-5 space-y-4 bg-white dark:bg-[#1c1c1e] shadow-2xl"
        style={{ border: "1px solid var(--app-border)" }}
      >
        <div className="text-center space-y-1">
          <p className="text-2xl">🔑</p>
          <h3 className="font-bold text-base">Новий PIN для {staffName}</h3>
        </div>

        <div
          className="rounded-2xl py-4 text-center"
          style={{ background: "var(--app-surface-2)", border: "1px solid var(--app-border)" }}
        >
          <span
            className="font-mono text-4xl font-extrabold tracking-[0.4em] pl-[0.4em]"
            data-testid="issued-pin"
          >
            {pin}
          </span>
        </div>

        <p className="text-[11px] leading-snug opacity-70 text-center">
          PIN показано лише зараз: у системі зберігається тільки його хеш. Запишіть і передайте працівнику.
          Якщо загубиться, можна видати новий. Старий PIN і сесії працівника на касі вже недійсні.
        </p>

        <div className="flex gap-2">
          <button
            type="button"
            onClick={copy}
            className="app-press flex-1 rounded-xl py-2.5 text-xs font-semibold border border-[var(--app-border)]"
          >
            {copied ? "✓ Скопійовано" : "📋 Копіювати"}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="app-press flex-1 rounded-xl py-2.5 text-xs font-bold"
            style={{ background: "var(--tg-theme-button-color)", color: "var(--tg-theme-button-text-color)" }}
          >
            Готово
          </button>
        </div>
      </div>
    </div>
  );
}
