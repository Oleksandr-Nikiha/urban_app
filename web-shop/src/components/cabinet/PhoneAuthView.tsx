import { useState } from "react";
import { CUSTOMER_STORAGE_KEY, type SavedCustomer } from "../../types/user.ts";
import {
  formatPhoneOnInput,
  handlePhoneKeyDown,
  isValidUkrainianPhone,
  normalizeE164Phone,
} from "../../utils/phone.ts";
import { TelegramLoginWidget, type TelegramUser } from "./TelegramLoginWidget.tsx";

export interface PhoneAuthViewProps {
  onTelegramAuth: (user: TelegramUser) => void;
  /** Гість зберіг контакти; для оформлення замовлення — одразу перейти до чекауту. */
  onGuestContinue?: () => void;
  onCancel?: () => void;
  authReason?: "cabinet" | "checkout" | null;
  brandName?: string;
  cartEmoji?: string;
}

// Вхід на сайті — лише через Telegram. Номер, введений на сайті, нічого не доводить
// (його можна вписати чужий), тому вкладка «Без входу» лише запам'ятовує контакти
// для оформлення замовлення: без акаунта, історії та бонусів (аудит безпеки №5).
// Номер підтверджується в боті кнопкою «Поділитися номером телефону».
export function PhoneAuthView({
  onTelegramAuth,
  onGuestContinue,
  onCancel,
  authReason,
  brandName,
  cartEmoji = "🛍️",
}: PhoneAuthViewProps) {
  const [method, setMethod] = useState<"telegram" | "guest">("telegram");
  const [phone, setPhone] = useState("+380");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [guestSaved, setGuestSaved] = useState(false);

  const botUsername = import.meta.env.VITE_TELEGRAM_BOT_USERNAME || "urban_bites_tst_bot";

  const handleGuestSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!isValidUkrainianPhone(phone)) {
      setError("Введіть коректний номер телефону (наприклад, +380 67 123 45 67)");
      return;
    }
    setError(null);

    let saved: SavedCustomer = { name: "", phone: "", street: "", house: "", apartment: "" };
    try {
      const raw = localStorage.getItem(CUSTOMER_STORAGE_KEY);
      if (raw) saved = { ...saved, ...JSON.parse(raw) };
    } catch {}
    saved = { ...saved, name: name.trim() || saved.name, phone: normalizeE164Phone(phone) };
    try {
      localStorage.setItem(CUSTOMER_STORAGE_KEY, JSON.stringify(saved));
    } catch {}

    if (onGuestContinue) {
      onGuestContinue();
    } else {
      setGuestSaved(true);
    }
  };

  return (
    <div className="space-y-5 animate-in fade-in duration-150 py-1 text-[#F1F5F9]">
      {/* Заголовок */}
      <div className="text-center space-y-1">
        <h3 className="font-display text-lg sm:text-xl font-bold text-white">
          {authReason === "checkout"
            ? "Швидкий вхід для замовлення"
            : brandName
            ? `Авторизація в ${brandName}`
            : "Авторизація в Urban Bites"}
        </h3>
        <p className="text-xs text-[#94A3B8] max-w-sm mx-auto">
          {authReason === "checkout"
            ? "Увійдіть для збереження адрес, історії замовлень та нарахування бонусів URBAN CLUB"
            : "Увійдіть через Telegram, щоб бачити історію замовлень і бонуси URBAN CLUB"}
        </p>
      </div>

      {authReason === "checkout" && (
        <div className="p-3.5 rounded-2xl bg-amber-950/40 border border-amber-500/30 text-amber-200 text-xs flex items-center gap-2.5 font-medium shadow-2xs">
          <span className="text-lg shrink-0">{cartEmoji}</span>
          <span className="leading-snug">
            <strong>Ваш кошик збережено!</strong> Увійдіть або оберіть «Без входу» — і одразу повернетесь до оформлення.
          </span>
        </div>
      )}

      {/* Перемикач: вхід через Telegram або оформлення без входу */}
      <div className="flex bg-[#121417] p-1 rounded-2xl text-xs font-bold border border-white/10">
        <button
          type="button"
          onClick={() => {
            setMethod("telegram");
            setError(null);
          }}
          className={`flex-1 py-2 px-3 rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5 ${
            method === "telegram"
              ? "bg-[var(--brand-primary,#D34528)] text-white shadow-xs"
              : "text-[#94A3B8] hover:text-white"
          }`}
        >
          <span>✈️</span>
          <span>Увійти через Telegram</span>
        </button>
        <button
          type="button"
          onClick={() => {
            setMethod("guest");
            setError(null);
          }}
          className={`flex-1 py-2 px-3 rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5 ${
            method === "guest"
              ? "bg-[#2A313C] text-white shadow-xs border border-white/10"
              : "text-[#94A3B8] hover:text-white"
          }`}
        >
          <span>📱</span>
          <span>Без входу</span>
        </button>
      </div>

      {/* Спосіб 1: Telegram — єдиний вхід в акаунт */}
      {method === "telegram" && (
        <div className="space-y-4">
          <div className="bg-[#181B22] p-6 rounded-2xl border border-white/10 flex flex-col items-center justify-center gap-4 text-center shadow-xl">
            <div className="w-12 h-12 rounded-full bg-[#2AABEE]/20 flex items-center justify-center text-2xl text-[#2AABEE] border border-[#2AABEE]/30">
              ✈️
            </div>

            <div className="space-y-1">
              <h4 className="text-sm font-bold text-white">Вхід через Telegram</h4>
              <p className="text-[11px] text-[#94A3B8]">
                Історія замовлень, адреси та бонуси URBAN CLUB зберігаються у вашому акаунті
              </p>
            </div>

            <div className="pt-1 pb-1">
              <TelegramLoginWidget
                botName={botUsername}
                onAuth={onTelegramAuth}
                buttonSize="large"
                cornerRadius={20}
              />
            </div>

            <div className="w-full pt-2 border-t border-white/10 flex flex-col gap-2">
              <a
                href={`https://t.me/${botUsername}?start=verify_phone`}
                target="_blank"
                rel="noreferrer"
                className="w-full bg-[#2A313C] hover:bg-[#343D4B] text-white py-3 px-4 rounded-xl font-bold text-xs sm:text-sm shadow-xs transition-all flex items-center justify-center gap-2 border border-white/10"
              >
                <span>🤖</span>
                <span>Підтвердити номер у @{botUsername}</span>
              </a>
              <p className="text-[10px] text-[#94A3B8]">
                Після входу підтвердіть номер у боті — тоді на сайті з'являться ваші замовлення за цим номером
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Спосіб 2: Без входу — лише контакти для оформлення замовлення */}
      {method === "guest" && guestSaved && (
        <div className="bg-[#181B22] p-5 sm:p-6 rounded-2xl border border-emerald-500/30 space-y-3 shadow-xl text-center">
          <p className="text-sm font-bold text-emerald-300">✓ Контакти збережено</p>
          <p className="text-xs text-[#CBD5E1]">
            Підставимо ім'я та номер під час оформлення замовлення. Історія замовлень і бонуси
            доступні після входу через Telegram.
          </p>
          <button
            type="button"
            onClick={() => setMethod("telegram")}
            className="text-xs font-bold text-[var(--brand-primary,#E2583E)] hover:underline cursor-pointer"
          >
            Увійти через Telegram →
          </button>
        </div>
      )}

      {method === "guest" && !guestSaved && (
        <form onSubmit={handleGuestSubmit} className="space-y-4">
          <div className="bg-[#181B22] p-5 sm:p-6 rounded-2xl border border-white/10 space-y-4 shadow-xl">
            <p className="text-[11px] text-[#94A3B8] leading-relaxed">
              Замовити можна і без акаунта. Збережемо ім'я та номер на цьому пристрої, щоб
              не вводити їх щоразу. Історія замовлень і бонуси — лише після входу через Telegram.
            </p>

            <div className="space-y-1">
              <label className="block text-xs font-bold text-white">
                Номер телефону <span className="text-[var(--brand-primary,#E2583E)]">*</span>
              </label>
              <input
                type="tel"
                value={phone}
                onChange={(e) => setPhone(formatPhoneOnInput(e.target.value, phone))}
                onKeyDown={handlePhoneKeyDown}
                placeholder="+380 (__) ___-__-__"
                required
                className="w-full bg-[#121417] border border-white/10 rounded-xl px-3.5 py-2.5 text-sm font-semibold text-white placeholder:text-[#64748B] focus:outline-none focus:ring-2 focus:ring-[var(--brand-primary,#D34528)]/40 focus:border-[var(--brand-primary,#D34528)] transition-all"
              />
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-bold text-white">
                Ваше ім'я <span className="text-xs text-[#94A3B8] font-normal">(за бажанням)</span>
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Олександр"
                className="w-full bg-[#121417] border border-white/10 rounded-xl px-3.5 py-2.5 text-sm font-semibold text-white placeholder:text-[#64748B] focus:outline-none focus:ring-2 focus:ring-[var(--brand-primary,#D34528)]/40 focus:border-[var(--brand-primary,#D34528)] transition-all"
              />
            </div>

            {error && (
              <div className="p-3 rounded-xl bg-red-950/40 border border-red-500/30 text-red-300 text-xs font-medium">
                {error}
              </div>
            )}

            <button
              type="submit"
              className="w-full bg-[#2A313C] hover:bg-[#343D4B] text-white py-3.5 px-4 rounded-xl font-bold text-sm border border-white/10 transition-all active:scale-98 cursor-pointer flex items-center justify-center gap-2"
            >
              <span>{onGuestContinue ? "Продовжити оформлення" : "Зберегти контакти"}</span>
              <span>→</span>
            </button>
          </div>
        </form>
      )}

      {/* Переваги URBAN CLUB */}
      <div className="bg-[#181B22] p-4 rounded-xl border border-white/10 text-xs space-y-2 text-[#CBD5E1]">
        <div className="flex items-start gap-2">
          <span className="text-base shrink-0">🎁</span>
          <span><strong className="text-[#F1F5F9]">+50 вітальних бонусів:</strong> одноразово, коли підтвердите номер у нашому Telegram-боті (1 бонус = 1 ₴)</span>
        </div>
        <div className="flex items-start gap-2">
          <span className="text-base shrink-0">🔄</span>
          <span><strong className="text-[#F1F5F9]">Єдина мережа:</strong> бонуси та історія діють по всій мережі закладів Urban Bites</span>
        </div>
        <div className="flex items-start gap-2">
          <span className="text-base shrink-0">📍</span>
          <span><strong className="text-[#F1F5F9]">Збереження адрес:</strong> швидке оформлення замовлення без повторного вводу</span>
        </div>
      </div>

      {onCancel && (
        <button
          type="button"
          onClick={onCancel}
          className="w-full text-center text-xs text-[#94A3B8] hover:text-[#F1F5F9] font-semibold pt-1 cursor-pointer transition-colors"
        >
          ← Повернутися до кабінету
        </button>
      )}
    </div>
  );
}
