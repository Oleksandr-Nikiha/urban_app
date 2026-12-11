import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";

import { hasTelegramAuth } from "@/api/client";
import { keys } from "@/api/queries";
import { ScreenTitle } from "@/components/ui";
import { haptic, hapticNotify, verifyPhoneViaBot } from "@/telegram/sdk";

// Номер, введений вручну, нічого не доводить (його можна вписати чужий), тому
// «входу за номером» немає: клієнт або реєструється, або підтверджує номер
// через бота — тоді бот сам прив'яже наявний запис із цим номером (замовлення
// на сайті чи в закладі, бонуси) до Telegram-акаунта (аудит безпеки №5).
export function GuestAuthSection() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [isVerifying, setIsVerifying] = useState(false);
  const [contactSent, setContactSent] = useState(false);

  const handleVerifyPhone = async () => {
    haptic("light");
    setIsVerifying(true);
    try {
      if (!(await verifyPhoneViaBot())) return;
      hapticNotify("success");
      setContactSent(true);
      // Бот обробляє контакт асинхронно — перепитуємо профіль кілька разів;
      // щойно /me поверне користувача, сторінка профілю покаже його сама.
      for (const delay of [800, 1500, 2500, 4000]) {
        await new Promise((resolve) => setTimeout(resolve, delay));
        await qc.invalidateQueries({ queryKey: keys.me });
      }
    } finally {
      setIsVerifying(false);
    }
  };

  return (
    <div className="pb-8">
      <ScreenTitle>Профіль</ScreenTitle>
      <div className="app-rise space-y-4 px-4">
        <div className="app-card rounded-2xl p-5 text-center">
          <div className="mb-3 text-4xl">{hasTelegramAuth() ? "👋" : "👤"}</div>
          <h2 className="text-lg font-bold">Авторизація в Urban Bites</h2>
          <p className="mt-2 text-xs leading-relaxed opacity-70">
            Зареєструйтесь або підтвердьте номер телефону через Telegram, щоб накопичувати
            бонуси, зберігати адреси та швидко повторювати замовлення.
          </p>

          <div
            className="mt-4 rounded-xl p-3.5 text-left text-xs"
            style={{ background: "var(--app-surface-2)" }}
          >
            <p className="mb-1.5 text-sm font-semibold">🎁 Переваги URBAN CLUB:</p>
            <ul className="list-inside list-disc space-y-1 opacity-80">
              <li>+50 вітальних бонусів після підтвердження номера</li>
              <li>Єдиний бонусний рахунок у всій мережі Urban Bites</li>
              <li>Автозбереження адрес доставки</li>
              <li>Історія та швидке повторення замовлень</li>
            </ul>
          </div>

          <div className="mt-5 space-y-2.5">
            <button
              type="button"
              disabled={isVerifying}
              onClick={() => void handleVerifyPhone()}
              className="app-press flex w-full items-center justify-center gap-2 rounded-xl py-3 text-sm font-bold shadow-md transition-transform active:scale-98 disabled:opacity-50"
              style={{
                background: "var(--tg-theme-button-color)",
                color: "var(--tg-theme-button-text-color)",
              }}
            >
              <span>📱</span>
              <span>
                {isVerifying
                  ? "Очікуємо підтвердження…"
                  : "Підтвердити номер через Telegram"}
              </span>
            </button>
            <p className="text-[11px] leading-relaxed opacity-60">
              {contactSent
                ? "Номер надіслано боту. Профіль з'явиться за кілька секунд."
                : "Вже замовляли на сайті чи в закладі? Після підтвердження номера ми підтягнемо ваші бонуси та замовлення."}
            </p>

            <button
              type="button"
              onClick={() => {
                haptic("light");
                navigate("/register");
              }}
              className="app-press flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--app-border)] py-3 text-sm font-semibold transition-transform active:scale-98"
              style={{
                background: "var(--app-surface)",
                color: "var(--tg-theme-text-color)",
              }}
            >
              <span>📝</span>
              <span>Зареєструватися</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
