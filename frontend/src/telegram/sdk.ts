import {
  backButton,
  closingBehavior,
  hapticFeedback,
  init,
  miniApp,
  popup,
  requestContact,
  swipeBehavior,
  viewport,
} from "@telegram-apps/sdk-react";
import { enforceUrbanTheme, initThemeProtection } from "./themeOverride";

/**
 * Обгортки над SDK, які не падають поза Telegram.
 *
 * Mini App має працювати і в звичайному браузері (розробка, дебаг), а там
 * половини нативних можливостей немає. Тому кожен виклик — best effort:
 * не вийшло змонтувати кнопку чи смикнути вібрацію — не привід валити застосунок.
 */

let ready = false;

/**
 * Прибирає сторонні або порожні --tg-theme-* зі стилю <html>.
 */
function dropEmptyThemeVars(): void {
  const el = document.documentElement;
  for (let i = el.style.length - 1; i >= 0; i--) {
    const name = el.style[i];
    if (name.startsWith("--tg-theme-") && !el.style.getPropertyValue(name).trim()) {
      el.style.removeProperty(name);
    }
  }
}

/**
 * Застосовує фірмову урбаністичну колірну схему Urban Bites
 * замість стандартного синього кольору Telegram.
 */
function applyUrbanBrandTheme(): void {
  enforceUrbanTheme();

  try {
    const headerColor = "#12161A";
    if (miniApp.setHeaderColor.isAvailable()) {
      miniApp.setHeaderColor(headerColor as `#${string}`);
    }
    if (miniApp.setBackgroundColor.isAvailable()) {
      miniApp.setBackgroundColor(headerColor as `#${string}`);
    }
  } catch { /* ignore */ }
}


export function initSdk(): void {
  // Негайно застосовуємо фірмову колірну схему Urban Bites та вмикаємо захист теми
  initThemeProtection();
  applyUrbanBrandTheme();

  if (ready) return;

  // Сповіщаємо Telegram (як нативний клієнт, так і iframe у web.telegram.org)
  // що застосунок готовий, не чекаючи можливих винятків від sdk-react:
  try {
    const tg = (window as unknown as {
      Telegram?: {
        WebApp?: {
          ready?: () => void;
          expand?: () => void;
          setHeaderColor?: (c: string) => void;
          setBackgroundColor?: (c: string) => void;
        };
      };
    })?.Telegram?.WebApp;
    tg?.ready?.();
    tg?.expand?.();
    tg?.setHeaderColor?.("#12161A");
    tg?.setBackgroundColor?.("#12161A");
  } catch { /* ignore */ }
  try {
    if (typeof window !== "undefined" && window.parent && window.parent !== window) {
      window.parent.postMessage(JSON.stringify({ eventType: "web_app_ready", eventData: "" }), "*");
      window.parent.postMessage(JSON.stringify({ eventType: "web_app_expand", eventData: "" }), "*");
      window.parent.postMessage(JSON.stringify({ eventType: "web_app_set_header_color", eventData: { color: "#12161A" } }), "*");
      window.parent.postMessage(JSON.stringify({ eventType: "web_app_set_background_color", eventData: { color: "#12161A" } }), "*");
    }
  } catch { /* ignore */ }

  try {
    init();
    if (miniApp.mountSync.isAvailable()) {
      miniApp.mountSync();
    }
    try {
      if (miniApp.ready.isAvailable()) {
        miniApp.ready();
      }
    } catch { /* ignore */ }
    // Застосовуємо виключно фірмову тему Urban Bites.
    // НЕ викликаємо themeParams.bindCssVars(), оскільки Telegram надсилає сторонні кольори
    // (синій/блакитний клієнтський дефолт), які перебивають брендинг.
    dropEmptyThemeVars();
    applyUrbanBrandTheme();

    if (viewport.mount.isAvailable()) {
      void viewport.mount().then(() => {
        if (viewport.bindCssVars.isAvailable()) viewport.bindCssVars();
      }).catch(() => {});
    }
    try {
      if (swipeBehavior.mount.isAvailable()) {
        swipeBehavior.mount();
        if (swipeBehavior.disableVertical.isAvailable()) {
          swipeBehavior.disableVertical();
        }
      }
    } catch { /* swipeBehavior недоступний у звичайному браузері */ }
    try {
      if (closingBehavior.mount.isAvailable()) {
        closingBehavior.mount();
        if (closingBehavior.enableConfirmation.isAvailable()) {
          closingBehavior.enableConfirmation();
        }
      }
    } catch { /* closingBehavior недоступний у звичайному браузері */ }
    ready = true;
  } catch {
    // Поза Telegram і без моку — працюємо як звичайний веб-застосунок
  }
}

/**
 * Показує нативний попап Telegram (alert) або fallback на window.alert у браузері.
 */
export async function showAlert(message: string, title?: string): Promise<void> {
  try {
    if (popup.open.isAvailable()) {
      await popup.open({
        title,
        message,
        buttons: [{ id: "ok", type: "ok" }],
      });
      return;
    }
  } catch { /* ignore */ }

  try {
    const tg = (window as unknown as { Telegram?: { WebApp?: { showAlert?: (msg: string, cb?: () => void) => void } } })
      ?.Telegram?.WebApp;
    if (tg?.showAlert) {
      await new Promise<void>((resolve) => tg.showAlert!(message, resolve));
      return;
    }
  } catch { /* ignore */ }

  if (typeof window !== "undefined") {
    window.alert(title ? `${title}\n\n${message}` : message);
  }
}

/**
 * Показує нативний діалог підтвердження Telegram (confirm) або fallback на window.confirm.
 */
export async function showConfirm(message: string, title?: string): Promise<boolean> {
  try {
    if (popup.open.isAvailable()) {
      const buttonId = await popup.open({
        title,
        message,
        buttons: [
          { id: "ok", type: "ok" },
          { id: "cancel", type: "cancel" },
        ],
      });
      return buttonId === "ok";
    }
  } catch { /* ignore */ }

  try {
    const tg = (window as unknown as { Telegram?: { WebApp?: { showConfirm?: (msg: string, cb?: (res: boolean) => void) => void } } })
      ?.Telegram?.WebApp;
    if (tg?.showConfirm) {
      return await new Promise<boolean>((resolve) => tg.showConfirm!(message, (res) => resolve(Boolean(res))));
    }
  } catch { /* ignore */ }

  if (typeof window !== "undefined") {
    return window.confirm(title ? `${title}\n\n${message}` : message);
  }
  return false;
}

/** Нативна кнопка «Назад» у шапці Telegram. Повертає функцію відписки. */
export function showBackButton(onClick: () => void): () => void {
  try {
    if (!backButton.mount.isAvailable()) return () => {};
    backButton.mount();
    backButton.show();
    const off = backButton.onClick(onClick);
    return () => {
      off();
      try { backButton.hide(); } catch { /* вже розмонтовано */ }
    };
  } catch {
    return () => {};
  }
}

export function hideBackButton(): void {
  try { if (backButton.isMounted()) backButton.hide(); } catch { /* ignore */ }
}

/** Тактильний відгук на дії: додати в кошик, +/−, видалити. */
export function haptic(style: "light" | "medium" | "heavy" = "light"): void {
  try {
    if (hapticFeedback.impactOccurred.isAvailable()) {
      hapticFeedback.impactOccurred(style);
      return;
    }
  } catch { /* ignore */ }
  if (typeof navigator !== "undefined" && "vibrate" in navigator) {
    const ms = style === "heavy" ? 25 : style === "medium" ? 15 : 8;
    try { navigator.vibrate(ms); } catch { /* ignore */ }
  }
}

export function hapticNotify(type: "error" | "success" | "warning"): void {
  try {
    if (hapticFeedback.notificationOccurred.isAvailable()) {
      hapticFeedback.notificationOccurred(type);
      return;
    }
  } catch { /* ignore */ }
  if (typeof navigator !== "undefined" && "vibrate" in navigator) {
    const pattern = type === "error" ? [30, 40, 30] : [15, 30];
    try { navigator.vibrate(pattern); } catch { /* ignore */ }
  }
}

/** Відкриває посилання в Telegram (чат бота, канал тощо) */
export function openTelegramLink(url: string): void {
  try {
    const tg = (window as unknown as { Telegram?: { WebApp?: { openTelegramLink?: (url: string) => void } } })
      ?.Telegram?.WebApp;
    if (tg?.openTelegramLink) {
      tg.openTelegramLink(url);
      return;
    }
  } catch {
    /* ignore */
  }
  window.open(url, "_blank");
}

/** Закриває Telegram Mini App фрейм */
export function closeMiniApp(): void {
  try {
    const tg = (window as unknown as {
      Telegram?: {
        WebApp?: {
          close?: () => void;
          disableClosingConfirmation?: () => void;
        };
      };
    })?.Telegram?.WebApp;
    if (tg) {
      tg.disableClosingConfirmation?.();
      tg.close?.();
      return;
    }
  } catch {
    /* ignore */
  }
  try {
    if (closingBehavior.disableConfirmation.isAvailable()) {
      closingBehavior.disableConfirmation();
    }
  } catch {
    /* ignore */
  }
  try {
    if (miniApp.close.isAvailable()) {
      miniApp.close();
    }
  } catch {
    /* ignore */
  }
}

/**
 * Запитує нативний контакт у Telegram Mini App (Bot API 6.9+).
 * Спочатку пробує @telegram-apps/sdk requestContact(), потім window.Telegram.WebApp.requestContact().
 * Повертає номер телефону (string), true (успішно надіслано боту), false (користувач скасував),
 * або null (якщо клієнт не підтримує нативний метод).
 */
export async function requestTelegramContact(): Promise<string | boolean | null> {
  // 1. Спроба через @telegram-apps/sdk-react
  try {
    if (requestContact.isAvailable()) {
      const result = await requestContact();
      if (result?.contact?.phone_number) {
        return result.contact.phone_number;
      }
      return true;
    }
  } catch (err: unknown) {
    const errStr = String(err);
    if (
      errStr.includes("AccessDenied") ||
      errStr.includes("denied") ||
      errStr.includes("cancel") ||
      errStr.includes("User denied")
    ) {
      return false;
    }
    /* fallback to window.Telegram below */
  }

  // 2. Спроба через window.Telegram.WebApp.requestContact
  try {
    const tg = (window as unknown as {
      Telegram?: {
        WebApp?: {
          isVersionAtLeast?: (ver: string) => boolean;
          requestContact?: (cb: (shared: boolean) => void) => void;
        };
      };
    })?.Telegram?.WebApp;

    if (
      tg?.requestContact &&
      (typeof tg.isVersionAtLeast === "function" ? tg.isVersionAtLeast("6.9") : true)
    ) {
      return await new Promise<boolean>((resolve) => {
        try {
          tg.requestContact!((shared: boolean) => {
            resolve(Boolean(shared));
          });
        } catch {
          resolve(false);
        }
      });
    }
  } catch {
    /* ignore */
  }

  return null;
}

/** Бот, у якому клієнт підтверджує номер (кнопка «Поділитися номером телефону»). */
export function defaultBotUsername(): string {
  return import.meta.env.VITE_TELEGRAM_BOT_USERNAME || "urban_bites_tst_bot";
}

/**
 * Підтвердження номера через бота — єдиний спосіб, який сервер визнає (аудит №5):
 * бот отримує контакт саме цього Telegram-акаунта, позначає номер підтвердженим,
 * прив'язує наявний запис клієнта з цим номером і нараховує вітальні бонуси.
 * Спершу нативний запит контакту; якщо клієнт Telegram його не підтримує — чат бота
 * з /start verify_phone (Mini App закривається). Повертає true, якщо контакт надіслано.
 */
export async function verifyPhoneViaBot(botUsername?: string | null): Promise<boolean> {
  const result = await requestTelegramContact();
  if (result) return true;
  if (result === false) return false; // користувач скасував нативне вікно
  openTelegramLink(`https://t.me/${botUsername || defaultBotUsername()}?start=verify_phone`);
  setTimeout(() => {
    closeMiniApp();
  }, 100);
  return false;
}
