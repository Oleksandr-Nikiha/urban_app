import type { AdminUser } from "@/api/types";
import { haptic } from "@/telegram/sdk";
import { TelegramIdBadge } from "./TelegramIdBadge";
import { UserBonusPanel } from "./UserBonusPanel";
import { UserNoteField } from "./UserNoteField";
import { useBonusPanel } from "./useBonusPanel";

interface UserCardProps {
  user: AdminUser;
  isSuperAdmin?: boolean;
  onToggleBlock: () => void;
  onTogglePhoneVerified: () => void;
  onSaveNote: (note: string) => void;
  onAdjustBonuses?: (adjustment: number, reason: string) => void;
  onSetBonusBalance?: (balance: number, reason: string) => void;
  onDelete?: () => void;
  onPromoteToStaff?: () => void;
  isUpdating: boolean;
  isDeleting: boolean;
}

/** Картка клієнта в адмінці: статуси, контакти, дії (бонуси, персонал, верифікація, блокування) і примітка. */
export function UserCard({
  user,
  isSuperAdmin,
  onToggleBlock,
  onTogglePhoneVerified,
  onSaveNote,
  onAdjustBonuses,
  onSetBonusBalance,
  onDelete,
  onPromoteToStaff,
  isUpdating,
  isDeleting,
}: UserCardProps) {
  const bonus = useBonusPanel({ onAdjustBonuses, onSetBonusBalance });
  const { showBonusModal, setShowBonusModal } = bonus;

  return (
    <div
      className="app-card rounded-2xl p-3.5 sm:p-4 transition-all"
      style={{
        border: user.is_blocked ? "1px solid #ef4444" : "1px solid var(--app-border)",
        background: user.is_blocked
          ? "color-mix(in srgb, #ef4444 6%, var(--app-surface))"
          : "var(--app-surface)",
      }}
    >
      {/* Шапка картки клієнта: Ім'я, статуси та кнопка видалення */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
            <span className="text-base shrink-0">{user.is_blocked ? "⛔" : "👤"}</span>
            <span className="text-sm font-bold break-words leading-snug" title={user.full_name}>
              {user.full_name}
            </span>
            <span
              className="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold"
              style={{
                background: user.is_blocked
                  ? "color-mix(in srgb, #ef4444 20%, transparent)"
                  : "color-mix(in srgb, #10b981 20%, transparent)",
                color: user.is_blocked ? "#ef4444" : "#10b981",
              }}
            >
              {user.is_blocked ? "Заблоковано" : "Активний"}
            </span>
            <span
              className="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold"
              style={{
                background: user.is_phone_verified
                  ? "color-mix(in srgb, #10b981 15%, transparent)"
                  : "color-mix(in srgb, #f59e0b 15%, transparent)",
                color: user.is_phone_verified ? "#059669" : "#d97706",
              }}
            >
              {user.is_phone_verified ? "✓ Верифіковано" : "⚠️ Не верифіковано"}
            </span>
            <span
              className="shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-bold"
              style={{
                background: "color-mix(in srgb, #f59e0b 20%, transparent)",
                color: "#d97706",
              }}
            >
              ✨ {user.bonus_balance ?? 0} б.
            </span>
          </div>
        </div>

        {isSuperAdmin && onDelete && (
          <button
            type="button"
            onClick={() => {
              haptic("light");
              onDelete();
            }}
            disabled={isDeleting}
            title="Видалити користувача"
            className="app-press shrink-0 flex h-7 w-7 items-center justify-center rounded-lg text-xs opacity-60 hover:opacity-100 transition cursor-pointer"
            style={{
              background: "color-mix(in srgb, #ef4444 12%, var(--app-surface-2))",
              border: "1px solid color-mix(in srgb, #ef4444 25%, transparent)",
            }}
          >
            🗑️
          </button>
        )}
      </div>

      {/* Інформація про клієнта: Телефон, Telegram ID, замовлення, дата */}
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs opacity-80">
        <a href={`tel:${user.phone}`} className="font-semibold text-blue-500 hover:underline">
          📞 {user.phone}
        </a>
        <TelegramIdBadge telegramId={user.telegram_id} />
        <span>🛍️ Замовлень: {user.orders_count}</span>
        <span>📅 {user.created_at}</span>
      </div>
      {user.delivery_address && (
        <p className="mt-1 text-xs opacity-60 break-words">📍 Адреса: {user.delivery_address}</p>
      )}

      {/* Рядок дій: Бонуси, Персонал, Верифікація, Блокування */}
      <div className="mt-3 pt-2.5 border-t flex flex-wrap items-center gap-1.5" style={{ borderColor: "var(--app-border)" }}>
        {isSuperAdmin && onAdjustBonuses && (
          <button
            type="button"
            onClick={() => {
              haptic("light");
              setShowBonusModal(!showBonusModal);
            }}
            title="Керування бонусами клієнта"
            className="app-press flex h-7 items-center justify-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold transition cursor-pointer"
            style={{
              background: showBonusModal
                ? "#d97706"
                : "color-mix(in srgb, #f59e0b 18%, var(--app-surface-2))",
              color: showBonusModal ? "#ffffff" : "#d97706",
              border: "1px solid color-mix(in srgb, #f59e0b 35%, transparent)",
            }}
          >
            <span>✨</span>
            <span>Бонуси ({user.bonus_balance ?? 0})</span>
          </button>
        )}

        {onPromoteToStaff && (
          <button
            type="button"
            onClick={() => {
              haptic("light");
              onPromoteToStaff();
            }}
            title="Призначити співробітником"
            className="app-press flex h-7 items-center justify-center gap-1 rounded-lg px-2.5 text-xs font-semibold transition cursor-pointer"
            style={{
              background: "color-mix(in srgb, #3b82f6 15%, var(--app-surface-2))",
              color: "#3b82f6",
              border: "1px solid color-mix(in srgb, #3b82f6 30%, transparent)",
            }}
          >
            <span>👔</span>
            <span>У персонал</span>
          </button>
        )}

        <button
          type="button"
          onClick={() => {
            haptic("light");
            const action = user.is_phone_verified
              ? "зняти верифікацію телефону"
              : "встановити верифікацію телефону";
            if (
              window.confirm(
                `Ви впевнені, що хочете ${action} для клієнта ${user.full_name}? ${
                  user.is_phone_verified
                    ? "Клієнт зможе самостійно змінити свій номер у профілі."
                    : ""
                }`,
              )
            ) {
              onTogglePhoneVerified();
            }
          }}
          disabled={isUpdating}
          title={
            user.is_phone_verified
              ? "Зняти верифікацію (дозволити клієнту змінити телефон)"
              : "Позначити телефон як верифікований"
          }
          className="app-press flex h-7 items-center justify-center gap-1 rounded-lg px-2.5 text-xs font-semibold transition cursor-pointer"
          style={{
            background: user.is_phone_verified
              ? "color-mix(in srgb, #f59e0b 15%, var(--app-surface-2))"
              : "color-mix(in srgb, #10b981 15%, var(--app-surface-2))",
            color: user.is_phone_verified ? "#d97706" : "#059669",
            border: "1px solid var(--app-border)",
          }}
        >
          <span>{user.is_phone_verified ? "📱✕" : "📱✓"}</span>
          <span>{user.is_phone_verified ? "Зняти вериф." : "Верифікувати"}</span>
        </button>

        <button
          type="button"
          onClick={() => {
            haptic("light");
            onToggleBlock();
          }}
          disabled={isUpdating}
          title={user.is_blocked ? "Розблокувати клієнта" : "Заблокувати клієнта"}
          className="app-press flex h-7 items-center justify-center gap-1 rounded-lg px-2.5 text-xs font-semibold transition cursor-pointer"
          style={{
            background: user.is_blocked
              ? "color-mix(in srgb, #10b981 15%, var(--app-surface-2))"
              : "color-mix(in srgb, #ef4444 15%, var(--app-surface-2))",
            color: user.is_blocked ? "#10b981" : "#ef4444",
            border: "1px solid var(--app-border)",
          }}
        >
          <span>{user.is_blocked ? "🔓" : "🚫"}</span>
          <span>{user.is_blocked ? "Розблокувати" : "Заблокувати"}</span>
        </button>
      </div>

      {/* Панель керування бонусами клієнта */}
      {showBonusModal && isSuperAdmin && (
        <UserBonusPanel user={user} isUpdating={isUpdating} bonus={bonus} />
      )}

      {/* Поле примітки до профілю */}
      <UserNoteField initialNote={user.admin_note || ""} isUpdating={isUpdating} onSaveNote={onSaveNote} />
    </div>
  );
}
