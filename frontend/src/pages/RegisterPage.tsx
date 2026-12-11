import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { retrieveLaunchParams } from "@telegram-apps/sdk-react";

import { useMe, useRegister } from "@/api/queries";
import type { User } from "@/api/types";
import { AddressSelector } from "@/components/delivery/AddressSelector";
import { useBackButton } from "@/hooks/useBackButton";
import { haptic, hapticNotify, verifyPhoneViaBot } from "@/telegram/sdk";

/** Ім'я з Telegram — як підказка в полі; користувач може змінити. */
function telegramFullName(): string {
  try {
    const user = retrieveLaunchParams().tgWebAppData?.user;
    return [user?.first_name, user?.last_name].filter(Boolean).join(" ");
  } catch {
    return "";
  }
}

export interface RegisterPageProps {
  onRegistered?: (user?: User) => void;
}

export function RegisterPage({ onRegistered }: RegisterPageProps = {}) {
  const navigate = useNavigate();

  useBackButton(() => {
    if (onRegistered) {
      navigate(-1);
    } else {
      navigate("/");
    }
  });

  const register = useRegister();
  const me = useMe();
  const [isVerifying, setIsVerifying] = useState(false);

  const [fullName, setFullName] = useState(telegramFullName);
  const [phone, setPhone] = useState("");
  const [address, setAddress] = useState("");

  const canSubmitRegister = fullName.trim().length > 1 && phone.trim().length >= 9;

  const inputStyle = {
    background: "var(--app-surface)",
    color: "var(--tg-theme-text-color)",
  };

  const handleSuccess = (user?: User) => {
    hapticNotify("success");
    if (onRegistered) {
      onRegistered(user);
    } else {
      navigate("/profile");
    }
  };

  // Вже замовляли на сайті чи в закладі: бот прив'яже запис із підтвердженим
  // номером до цього Telegram-акаунта (аудит №5). «Входу за номером» немає —
  // введений вручну номер нічого не доводить.
  const handleVerifyPhone = async () => {
    haptic("light");
    setIsVerifying(true);
    try {
      if (!(await verifyPhoneViaBot())) return;
      for (const delay of [800, 1500, 2500, 4000]) {
        await new Promise((resolve) => setTimeout(resolve, delay));
        const { data } = await me.refetch();
        if (data) {
          handleSuccess(data);
          return;
        }
      }
    } finally {
      setIsVerifying(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col px-4 pt-6">
        <form
          className="flex flex-1 flex-col"
          onSubmit={(e) => {
            e.preventDefault();
            if (!canSubmitRegister) return;
            register.mutate(
              {
                full_name: fullName.trim(),
                phone: phone.trim(),
                delivery_address: address.trim() || null,
              },
              {
                onError: () => hapticNotify("error"),
                onSuccess: handleSuccess,
              },
            );
          }}
        >
          <h1 className="text-2xl font-bold">Вітаємо в Urban Bites 👋</h1>
          <p className="mt-2 text-sm opacity-70">
            Розкажіть, як до вас звертатись і куди везти замовлення. Це одноразово.
          </p>

          <div className="mt-6 space-y-3">
            <label className="block">
              <span className="text-sm font-medium opacity-70">Ім'я *</span>
              <input
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Олександр"
                className="mt-1 w-full rounded-xl px-4 py-3 outline-none"
                style={inputStyle}
              />
            </label>

            <label className="block">
              <span className="text-sm font-medium opacity-70">Телефон *</span>
              <input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                type="tel"
                inputMode="tel"
                placeholder="+380671234567"
                className="mt-1 w-full rounded-xl px-4 py-3 outline-none"
                style={inputStyle}
              />
            </label>

            <div
              className="rounded-2xl border border-[var(--app-border)] p-3.5"
              style={{ background: "var(--app-surface)" }}
            >
              <span className="mb-2 block text-xs font-semibold uppercase tracking-wider opacity-60">
                Адреса доставки (необов'язково)
              </span>
              <AddressSelector required={false} onChange={(full) => setAddress(full)} />
              <span className="mt-2 block text-xs opacity-50">
                Можна вказати пізніше або обрати самовивіз при оформленні замовлення
              </span>
            </div>
          </div>

          {register.isError && (
            <div className="mt-3 space-y-2">
              <p className="text-sm text-red-500">{register.error.message}</p>
              <button
                type="button"
                onClick={() => void handleVerifyPhone()}
                className="text-xs font-semibold text-[var(--tg-theme-button-color)] underline"
              >
                Номер уже зареєстровано? Підтвердити його через Telegram →
              </button>
            </div>
          )}

          <div className="flex-1" />

          <button
            type="submit"
            disabled={!canSubmitRegister || register.isPending}
            className="mb-3 mt-6 w-full rounded-xl py-3 font-semibold disabled:opacity-40"
            style={{
              background: "var(--tg-theme-button-color)",
              color: "var(--tg-theme-button-text-color)",
            }}
          >
            {register.isPending ? "Зберігаємо…" : "Зберегти"}
          </button>

          <button
            type="button"
            disabled={isVerifying}
            onClick={() => void handleVerifyPhone()}
            className="mb-4 text-center text-xs opacity-60 hover:opacity-100 disabled:opacity-40"
            style={{ marginBottom: "calc(1rem + env(safe-area-inset-bottom))" }}
          >
            {isVerifying ? (
              "Очікуємо підтвердження номера…"
            ) : (
              <>
                Вже замовляли на сайті чи в закладі?{" "}
                <span className="font-semibold underline">Підтвердити номер через Telegram</span>
              </>
            )}
          </button>
        </form>
    </div>
  );
}
