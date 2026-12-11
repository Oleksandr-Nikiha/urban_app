import { useEffect, useRef } from "react";

export interface TelegramUser {
  id: number;
  first_name?: string;
  last_name?: string;
  username?: string;
  photo_url?: string;
  auth_date: number;
  hash: string;
}

interface TelegramLoginWidgetProps {
  botName: string;
  onAuth: (user: TelegramUser) => void;
  buttonSize?: "large" | "medium" | "small";
  cornerRadius?: number;
  requestAccess?: "write";
  showUserPic?: boolean;
  className?: string;
}

// Режим data-onauth не використовуємо: віджет перетворює його рядок на функцію
// через eval, а це блокує Content-Security-Policy без 'unsafe-eval'.
// Натомість data-auth-url: після входу віджет переходить на цю адресу,
// дописавши дані користувача. Адреса — поточна сторінка з маркером у фрагменті,
// тож це перехід усередині сторінки (без перезавантаження), а дані входу
// не йдуть на сервер, у його логи чи Referer.
const AUTH_HASH_MARKER = "#tgauth";

function buildAuthUrl(): string {
  const { origin, pathname, search } = window.location;
  return `${origin}${pathname}${search}${AUTH_HASH_MARKER}`;
}

/**
 * Забирає дані входу, які віджет дописав у фрагмент адреси
 * (`#tgauth?id=...&hash=...` або `#tgauth&id=...`, якщо в адресі вже є `?`),
 * і одразу прибирає їх з адресного рядка та історії.
 */
export function consumeTelegramAuthHash(): TelegramUser | null {
  const { hash, pathname, search } = window.location;
  if (!hash.startsWith(AUTH_HASH_MARKER)) return null;
  window.history.replaceState(window.history.state, "", `${pathname}${search}`);

  const params = new URLSearchParams(hash.slice(AUTH_HASH_MARKER.length + 1));
  const id = Number(params.get("id"));
  const authDate = Number(params.get("auth_date"));
  const signature = params.get("hash");
  if (!Number.isSafeInteger(id) || id <= 0 || !Number.isSafeInteger(authDate) || !signature) {
    return null;
  }

  const user: TelegramUser = { id, auth_date: authDate, hash: signature };
  for (const key of ["first_name", "last_name", "username", "photo_url"] as const) {
    const value = params.get(key);
    if (value !== null) user[key] = value;
  }
  return user;
}

export function TelegramLoginWidget({
  botName,
  onAuth,
  buttonSize = "large",
  cornerRadius,
  requestAccess = "write",
  showUserPic = true,
  className = "",
}: TelegramLoginWidgetProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const onAuthRef = useRef(onAuth);
  onAuthRef.current = onAuth;

  // Висота кнопки Telegram: large = 40px, medium = 28px, small = 20px.
  // Для симетричного pill-овалу радіус має бути половиною висоти:
  const defaultRadius = buttonSize === "large" ? 20 : buttonSize === "medium" ? 14 : 10;
  const radius = cornerRadius ?? defaultRadius;

  useEffect(() => {
    const handleAuthHash = () => {
      const user = consumeTelegramAuthHash();
      if (user) onAuthRef.current(user);
    };
    handleAuthHash();
    window.addEventListener("hashchange", handleAuthHash);
    return () => window.removeEventListener("hashchange", handleAuthHash);
  }, []);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    container.innerHTML = "";

    const script = document.createElement("script");
    script.src = "https://telegram.org/js/telegram-widget.js?22";
    script.async = true;
    script.setAttribute("data-telegram-login", botName);
    script.setAttribute("data-size", buttonSize);
    // Передаємо коректний радіус у Telegram, щоб і кнопка, і аватар мали правильні заокруглення
    script.setAttribute("data-radius", String(radius));
    script.setAttribute("data-request-access", requestAccess);
    script.setAttribute("data-userpic", showUserPic ? "true" : "false");
    script.setAttribute("data-auth-url", buildAuthUrl());

    container.appendChild(script);

    // Забезпечуємо повну прозорість iframe та обрізання радіуса без чорних кутів у браузері
    const applyIframeFix = () => {
      const iframe = container.querySelector("iframe");
      if (iframe) {
        iframe.setAttribute("allowtransparency", "true");
        iframe.style.colorScheme = "light";
        iframe.style.backgroundColor = "transparent";
        iframe.style.border = "none";
        iframe.style.borderRadius = `${radius}px`;
        iframe.style.overflow = "hidden";
        iframe.style.display = "block";
      }
    };

    const observer = new MutationObserver(() => {
      applyIframeFix();
    });
    observer.observe(container, { childList: true, subtree: true });

    const t1 = setTimeout(applyIframeFix, 100);
    const t2 = setTimeout(applyIframeFix, 300);
    const t3 = setTimeout(applyIframeFix, 800);

    return () => {
      observer.disconnect();
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
      if (container) {
        container.innerHTML = "";
      }
    };
  }, [botName, buttonSize, radius, requestAccess, showUserPic]);

  return (
    <div
      ref={containerRef}
      style={{
        colorScheme: "light",
        backgroundColor: "transparent",
        borderRadius: `${radius}px`,
        overflow: "hidden",
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        minHeight: buttonSize === "large" ? "40px" : buttonSize === "medium" ? "28px" : "20px",
      }}
      className={`relative select-none ${className}`}
    />
  );
}
