const API_BASE = "/urban-bites/api";
import { getAuthHeaders, getAuthToken, resetExpiredSession } from "../types/user.ts";
import type {
  Category,
  DeliveryAddress,
  LocationInfo,
  ProductDetail,
  ProductListItem,
} from "../types/catalog.ts";
import type { CaptchaConfig, OrderOut, WebOrderCreatePayload } from "../types/order.ts";
import { brand } from "../brand/index.ts";

export const LOCATION_ID = brand.locationId;

export const DEFAULT_PRODUCT_IMAGE = brand.images.productFallback;

export function getImageUrl(path: string | null | undefined): string {
  if (!path) return DEFAULT_PRODUCT_IMAGE;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  if (path.startsWith("/api/")) return path.replace(/^\/api/, API_BASE);
  if (path.startsWith("/uploads/")) return `${API_BASE}${path}`;
  if (path.startsWith("/")) return path;
  return `/${path}`;
}

export async function fetchCategories(locationId: number = LOCATION_ID): Promise<Category[]> {
  const res = await fetch(`${API_BASE}/categories?location_id=${locationId}`);
  if (!res.ok) throw new Error("Не вдалося завантажити категорії");
  return res.json();
}

export async function fetchProductsByCategory(categoryId: number): Promise<ProductListItem[]> {
  const res = await fetch(`${API_BASE}/categories/${categoryId}/products`);
  if (!res.ok) throw new Error("Не вдалося завантажити страви категорії");
  return res.json();
}

export async function fetchProductDetail(productId: number): Promise<ProductDetail> {
  const res = await fetch(`${API_BASE}/products/${productId}`);
  if (!res.ok) throw new Error("Не вдалося завантажити інформацію про страву");
  return res.json();
}

export async function fetchLocationInfo(locationId: number = LOCATION_ID): Promise<LocationInfo | null> {
  const res = await fetch(`${API_BASE}/locations`);
  if (!res.ok) throw new Error("Не вдалося завантажити інформацію про заклад");
  const list: LocationInfo[] = await res.json();
  return list.find((loc) => loc.id === locationId) || list[0] || null;
}

export async function fetchDeliveryAddresses(city: string = brand.deliveryCity): Promise<DeliveryAddress[]> {
  const res = await fetch(`${API_BASE}/delivery/addresses?city=${encodeURIComponent(city)}`);
  if (!res.ok) return [];
  return res.json();
}

export function saveOrderTrackingToken(orderId: number, token: string): void {
  try {
    localStorage.setItem(`urban_order_token_${orderId}`, token);
  } catch {}
}

export function getOrderTrackingToken(orderId: number): string | null {
  try {
    return localStorage.getItem(`urban_order_token_${orderId}`);
  } catch {
    return null;
  }
}

let captchaConfigPromise: Promise<CaptchaConfig | null> | null = null;

/** Налаштування капчі чекауту (кешується на сесію сторінки); null — вимкнена або недоступна. */
export function fetchCaptchaConfig(): Promise<CaptchaConfig | null> {
  if (!captchaConfigPromise) {
    captchaConfigPromise = fetch(`${API_BASE}/orders/web/captcha`)
      .then((res) => (res.ok ? (res.json() as Promise<CaptchaConfig>) : null))
      .then((cfg) => (cfg && cfg.site_key ? cfg : null))
      .catch(() => {
        captchaConfigPromise = null;
        return null;
      });
  }
  return captchaConfigPromise;
}

export async function submitWebOrder(payload: WebOrderCreatePayload): Promise<OrderOut> {
  const res = await fetch(`${API_BASE}/orders/web`, {
    method: "POST",
    headers: {
      ...getAuthHeaders(),
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Не вдалося оформити замовлення");
  }

  const data: OrderOut = await res.json();
  if (data.tracking_token) {
    saveOrderTrackingToken(data.id, data.tracking_token);
  }
  return data;
}

export async function fetchWebOrder(orderId: number, token?: string): Promise<OrderOut> {
  const tok = token || getOrderTrackingToken(orderId);
  const url = tok
    ? `${API_BASE}/orders/web/${orderId}?token=${encodeURIComponent(tok)}`
    : `${API_BASE}/orders/web/${orderId}`;

  const res = await fetch(url, {
    headers: {
      ...getAuthHeaders(),
    },
  });
  if (!res.ok) throw new Error("Замовлення не знайдено або доступ обмежено");
  const data: OrderOut = await res.json();
  if (data.tracking_token) {
    saveOrderTrackingToken(orderId, data.tracking_token);
  }
  return data;
}

export async function fetchWebOrdersHistory(
  params: { phone?: string; telegramId?: number } | string,
): Promise<OrderOut[]> {
  try {
    let query = "";
    if (typeof params === "string") {
      if (!params) return [];
      query = `phone=${encodeURIComponent(params)}`;
    } else {
      const parts: string[] = [];
      if (params.phone) parts.push(`phone=${encodeURIComponent(params.phone)}`);
      if (params.telegramId) parts.push(`telegram_id=${params.telegramId}`);
      if (parts.length === 0) return [];
      query = parts.join("&");
    }

    const res = await fetch(`${API_BASE}/orders/web/history?${query}`, {
      headers: {
        ...getAuthHeaders(),
      },
    });
    if (!res.ok) return [];
    return res.json();
  } catch {
    return [];
  }
}

export interface TelegramWidgetUser {
  id: number;
  first_name?: string;
  last_name?: string;
  username?: string;
  photo_url?: string;
  auth_date: number;
  hash: string;
}

export interface UserOut {
  id: number;
  telegram_id?: number | null;
  full_name: string;
  first_name?: string | null;
  last_name?: string | null;
  phone: string;
  delivery_address?: string | null;
  city?: string | null;
  street?: string | null;
  house?: string | null;
  floor?: string | null;
  apartment?: string | null;
  additional_address?: string | null;
  is_phone_verified: boolean;
  bonus_balance: number;
  client_code: string;
  bot_username?: string;
  auth_token?: string | null;
}

export async function authTelegramWidget(user: TelegramWidgetUser): Promise<UserOut> {
  const res = await fetch(`${API_BASE}/auth/telegram-widget`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(user),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Не вдалося авторизуватися через Telegram");
  }
  return res.json();
}

export interface WebProfileUpdatePayload {
  telegram_id?: number | null;
  phone?: string | null;
  full_name?: string | null;
  delivery_address?: string | null;
  city?: string | null;
  street?: string | null;
  house?: string | null;
  floor?: string | null;
  apartment?: string | null;
  additional_address?: string | null;
  bonus_balance?: number | null;
}

export async function fetchWebProfile(params: {
  telegram_id?: number | null;
  phone?: string | null;
}): Promise<UserOut | null> {
  const parts: string[] = [];
  // Номер міг змінитися на сервері (підтвердження в боті), тож за наявності
  // telegram_id застарілий локальний номер не передаємо — інакше сервер відповість 403.
  if (params.telegram_id) parts.push(`telegram_id=${params.telegram_id}`);
  else if (params.phone) parts.push(`phone=${encodeURIComponent(params.phone)}`);
  if (parts.length === 0) return null;

  const hadToken = Boolean(getAuthToken());
  try {
    const res = await fetch(`${API_BASE}/auth/web-profile?${parts.join("&")}`, {
      headers: {
        ...getAuthHeaders(),
      },
    });
    if (res.status === 401 && hadToken) {
      resetExpiredSession();
      return null;
    }
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export async function updateWebProfile(payload: WebProfileUpdatePayload): Promise<UserOut> {
  const res = await fetch(`${API_BASE}/auth/web-profile`, {
    method: "POST",
    headers: {
      ...getAuthHeaders(),
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Не вдалося зберегти профіль на сервері");
  }
  return res.json();
}

