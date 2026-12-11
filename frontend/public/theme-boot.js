// Миттєве застосування бренд-теми й сигнал готовності для Telegram Mini App.
// Окремий файл, а не inline-скрипт: так Content-Security-Policy не потребує
// 'unsafe-inline' чи хешу. Підключається звичайним (блокуючим) <script> у <head>,
// щоб відпрацювати до першого малювання сторінки.
(function() {
  function enforceTheme() {
    try {
      var el = document.documentElement;
      if (el && el.style) {
        el.style.setProperty("--tg-theme-bg-color", "#12161A", "important");
        el.style.setProperty("--tg-theme-secondary-bg-color", "#1A1F26", "important");
        el.style.setProperty("--tg-theme-text-color", "#F4F5F7", "important");
        el.style.setProperty("--tg-theme-hint-color", "#94A3B8", "important");
        el.style.setProperty("--tg-theme-link-color", "#E05338", "important");
        el.style.setProperty("--tg-theme-button-color", "#D34528", "important");
        el.style.setProperty("--tg-theme-button-text-color", "#FFFFFF", "important");
        el.style.setProperty("--app-surface", "#1A1F26", "important");
        el.style.setProperty("--app-surface-2", "#242B35", "important");
        el.style.setProperty("--app-surface-3", "#2E3744", "important");
        el.style.setProperty("--app-border", "#2E3744", "important");
        el.style.setProperty("--app-veil", "rgba(18, 22, 26, 0.88)", "important");
        el.style.colorScheme = "dark";
      }
      if (document.body && document.body.style) {
        document.body.style.backgroundColor = "#12161A";
        document.body.style.color = "#F4F5F7";
        document.body.style.colorScheme = "dark";
      }
    } catch(e) {}
  }

  function notifyTelegram() {
    enforceTheme();
    try {
      window.Telegram?.WebApp?.ready?.();
      window.Telegram?.WebApp?.expand?.();
      window.Telegram?.WebApp?.setHeaderColor?.("#12161A");
      window.Telegram?.WebApp?.setBackgroundColor?.("#12161A");
    } catch(e) {}
    try {
      if (window.parent && window.parent !== window) {
        window.parent.postMessage(JSON.stringify({ eventType: "web_app_ready", eventData: "" }), "*");
        window.parent.postMessage(JSON.stringify({ eventType: "web_app_expand", eventData: "" }), "*");
        window.parent.postMessage(JSON.stringify({ eventType: "web_app_set_header_color", eventData: { color: "#12161A" } }), "*");
        window.parent.postMessage(JSON.stringify({ eventType: "web_app_set_background_color", eventData: { color: "#12161A" } }), "*");
      }
      if (window.TelegramWebviewProxy) {
        window.TelegramWebviewProxy.postEvent("web_app_ready", "");
        window.TelegramWebviewProxy.postEvent("web_app_expand", "");
        window.TelegramWebviewProxy.postEvent("web_app_set_header_color", JSON.stringify({ color: "#12161A" }));
        window.TelegramWebviewProxy.postEvent("web_app_set_background_color", JSON.stringify({ color: "#12161A" }));
      }
    } catch(e) {}
  }
  enforceTheme();
  notifyTelegram();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", notifyTelegram);
  }
})();
