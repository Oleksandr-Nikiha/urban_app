import type {
  Category,
  CreateOrderPayload,
  CustomerData,
  PosAddItemsPayload,
  PosAuthResponse,
  PosCashOperationPayload,
  PosCloseTablePayload,
  PosCustomerRegisterPayload,
  PosCustomerRegisterResponse,
  PosOrder,
  PosOrderCancelPayload,
  PosOrderItemPayload,
  PosOrderItemUpdateQtyPayload,
  PosPinAuthPayload,
  PosShiftClosePayload,
  PosShiftOpenPayload,
  StaffListItem,
} from "../types";

export type { CreateOrderPayload };

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/urban-bites/api";

export const DEFAULT_PRODUCT_IMAGE =
  "https://images.unsplash.com/photo-1513104890138-7c749659a591?auto=format&fit=crop&w=600&q=80";

export function getImageUrl(path: string | null | undefined): string {
  if (!path) return DEFAULT_PRODUCT_IMAGE;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  if (path.startsWith("/api/")) return path.replace(/^\/api/, API_BASE);
  if (path.startsWith("/uploads/")) return `${API_BASE}${path}`;
  if (path.startsWith("/")) return path;
  return `/${path}`;
}

let currentPosToken: string | null = localStorage.getItem("pos_auth_token");

export function setPosAuthToken(token: string | null) {
  currentPosToken = token;
  if (token) {
    localStorage.setItem("pos_auth_token", token);
  } else {
    localStorage.removeItem("pos_auth_token");
  }
}

export function getPosAuthToken(): string | null {
  if (!currentPosToken) {
    currentPosToken = localStorage.getItem("pos_auth_token");
  }
  return currentPosToken;
}

let unauthorizedHandler: (() => void) | null = null;

/**
 * Обробник відхиленого токена POS (сесію завершено адміном, працівника деактивовано
 * або минув строк): App блокує екран, і працівник входить PIN-кодом заново.
 */
export function onPosUnauthorized(handler: (() => void) | null) {
  unauthorizedHandler = handler;
}

/** fetch для захищених запитів: на 401 скидає токен і викликає onPosUnauthorized. */
async function posFetch(input: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(input, init);
  if (res.status === 401 && getPosAuthToken()) {
    setPosAuthToken(null);
    unauthorizedHandler?.();
  }
  return res;
}

function authHeaders(extraHeaders: Record<string, string> = {}): Record<string, string> {
  const token = getPosAuthToken();
  const headers: Record<string, string> = { ...extraHeaders };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  return headers;
}

export async function fetchStaffList(): Promise<StaffListItem[]> {
  const res = await fetch(`${API_BASE}/pos/staff`);
  if (!res.ok) throw new Error("Не вдалося завантажити список персоналу");
  return res.json();
}

export async function authByPin(
  pin: string,
  staffId: number
): Promise<PosAuthResponse> {
  const body: PosPinAuthPayload = { pin, staff_id: staffId };
  const res = await fetch(`${API_BASE}/pos/auth/pin`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка авторизації" }));
    throw new Error(err.detail || "Невірний PIN-код");
  }
  const data = await res.json();
  if (data?.token) {
    setPosAuthToken(data.token);
  }
  return data;
}

export async function fetchMenu(locationId: number): Promise<Category[]> {
  const res = await posFetch(`${API_BASE}/pos/menu?location_id=${locationId}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Не вдалося завантажити меню закладу");
  return res.json();
}

export async function lookupCustomer(query: string): Promise<CustomerData> {
  const res = await posFetch(`${API_BASE}/pos/customer?query=${encodeURIComponent(query)}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Помилка пошуку гостя");
  return res.json();
}

export async function registerCustomer(
  phone: string,
  name?: string
): Promise<PosCustomerRegisterResponse> {
  const body: PosCustomerRegisterPayload = { phone, name: name || "Client" };
  const res = await posFetch(`${API_BASE}/pos/customer/register`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка реєстрації гостя" }));
    throw new Error(err.detail || "Не вдалося зареєструвати гостя");
  }
  return res.json();
}

export async function createPosOrder(payload: CreateOrderPayload) {
  const res = await posFetch(`${API_BASE}/pos/orders`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка створення замовлення" }));
    throw new Error(err.detail || "Не вдалося зберегти замовлення");
  }
  return res.json();
}

export async function toggleProductAvailability(productId: number, isAvailable: boolean) {
  const res = await posFetch(`${API_BASE}/pos/products/${productId}/availability`, {
    method: "PATCH",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ is_available: isAvailable }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка оновлення стоп-листа" }));
    throw new Error(err.detail || "Не вдалося оновити доступність страви");
  }
  return res.json();
}

export async function toggleItemServed(itemId: number) {
  const res = await posFetch(`${API_BASE}/pos/order-items/${itemId}/toggle-served`, {
    method: "PATCH",
    headers: authHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка зміни статусу страви" }));
    throw new Error(err.detail || "Не вдалося змінити статус страви");
  }
  return res.json();
}

export async function addItemsToOrder(
  orderId: number,
  items: PosOrderItemPayload[]
) {
  const body: PosAddItemsPayload = { items };
  const res = await posFetch(`${API_BASE}/pos/orders/${orderId}/items`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка додавання страв" }));
    throw new Error(err.detail || "Не вдалося додати страви");
  }
  return res.json();
}

export async function closeTableOrder(
  orderId: number,
  payload: PosCloseTablePayload
) {
  const res = await posFetch(`${API_BASE}/pos/orders/${orderId}/close-table`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка закриття столу" }));
    throw new Error(err.detail || "Не вдалося закрити стіл");
  }
  return res.json();
}

export async function fetchPosOrders(locationId: number): Promise<PosOrder[]> {
  const res = await posFetch(`${API_BASE}/pos/orders?location_id=${locationId}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Не вдалося завантажити замовлення");
  return res.json();
}

export async function updateOrderStatus(orderId: number, statusVal: string) {
  const res = await posFetch(`${API_BASE}/pos/orders/${orderId}/status?status_val=${statusVal}`, {
    method: "PATCH",
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Не вдалося змінити статус замовлення");
  return res.json();
}

export async function removeOrderItem(orderId: number, itemId: number) {
  const res = await posFetch(`${API_BASE}/pos/orders/${orderId}/items/${itemId}`, {
    method: "DELETE",
    headers: authHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка видалення страви" }));
    throw new Error(err.detail || "Не вдалося видалити страву");
  }
  return res.json();
}

export async function updateOrderItemQty(orderId: number, itemId: number, qty: number) {
  const body: PosOrderItemUpdateQtyPayload = { qty };
  const res = await posFetch(`${API_BASE}/pos/orders/${orderId}/items/${itemId}/qty`, {
    method: "PATCH",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка зміни кількості" }));
    throw new Error(err.detail || "Не вдалося змінити кількість");
  }
  return res.json();
}

export async function cancelPosOrder(
  orderId: number,
  reason: string,
  approverStaffId: number,
  approverPin: string
) {
  // PIN керуючого перевіряє сервер; токен сесії офіціанта не змінюється
  const body: PosOrderCancelPayload = {
    reason,
    approver_staff_id: approverStaffId,
    approver_pin: approverPin,
  };
  const res = await posFetch(`${API_BASE}/pos/orders/${orderId}/cancel`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка скасування замовлення" }));
    throw new Error(err.detail || "Не вдалося скасувати замовлення");
  }
  return res.json();
}

export async function fetchCurrentShift(locationId: number) {
  const res = await posFetch(`${API_BASE}/pos/shifts/current?location_id=${locationId}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Помилка завантаження зміни");
  return res.json();
}

export async function openPosShift(payload: PosShiftOpenPayload) {
  const res = await posFetch(`${API_BASE}/pos/shifts/open`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка відкриття зміни" }));
    throw new Error(err.detail || "Не вдалося відкрити зміну");
  }
  return res.json();
}

export async function addCashOperation(payload: PosCashOperationPayload) {
  const res = await posFetch(`${API_BASE}/pos/shifts/cash-op`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка операції з готівкою" }));
    throw new Error(err.detail || "Не вдалося виконати операцію з готівкою");
  }
  return res.json();
}

export async function closePosShift(payload: PosShiftClosePayload) {
  const res = await posFetch(`${API_BASE}/pos/shifts/close`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Помилка закриття зміни" }));
    throw new Error(err.detail || "Не вдалося закрити зміну");
  }
  return res.json();
}
