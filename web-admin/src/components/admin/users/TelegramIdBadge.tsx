import { useState } from "react";
import { haptic } from "@/telegram/sdk";

/** Telegram ID клієнта: клік копіює його в буфер. Для веб-клієнта без Telegram — позначка «Веб». */
export function TelegramIdBadge({ telegramId }: { telegramId?: number | null }) {
  const [copiedTid, setCopiedTid] = useState(false);

  const handleCopyTid = (e: React.MouseEvent) => {
    e.stopPropagation();
    haptic("light");
    if (!telegramId) return;
    const tidStr = String(telegramId);
    if (navigator?.clipboard?.writeText) {
      navigator.clipboard.writeText(tidStr).then(() => {
        setCopiedTid(true);
        setTimeout(() => setCopiedTid(false), 2000);
      });
    } else {
      const el = document.createElement("textarea");
      el.value = tidStr;
      document.body.appendChild(el);
      el.select();
      document.execCommand("copy");
      document.body.removeChild(el);
      setCopiedTid(true);
      setTimeout(() => setCopiedTid(false), 2000);
    }
  };

  return (
    telegramId ? (
      <button
        type="button"
        onClick={handleCopyTid}
        title="Натисніть, щоб скопіювати Telegram ID"
        className="app-press inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-xs font-mono font-semibold transition border cursor-pointer"
        style={{
          background: copiedTid
            ? "color-mix(in srgb, #10b981 20%, var(--app-surface-2))"
            : "var(--app-surface-2)",
          color: copiedTid ? "#10b981" : "inherit",
          borderColor: copiedTid ? "#10b981" : "var(--app-border)",
        }}
      >
        <span>🆔 {telegramId}</span>
        <span className="text-[10px] font-sans font-medium">
          {copiedTid ? "✓ Скопійовано" : "📋"}
        </span>
      </button>
    ) : (
      <span
        className="inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-xs font-mono opacity-60 border"
        style={{ borderColor: "var(--app-border)" }}
        title="Користувач зареєстрований через веб-сайт"
      >
        🌐 Веб
      </span>
    )
  );
}
