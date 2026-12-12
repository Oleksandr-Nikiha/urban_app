import { updateWebProfile } from "../../api/client.ts";
import type { CartItem } from "../../types/cart.ts";
import { LAST_ORDER_STORAGE_KEY, type OrderOut, type WebOrderItemPayload } from "../../types/order.ts";
import {
  CUSTOMER_STORAGE_KEY,
  ORDERS_HISTORY_STORAGE_KEY,
  saveSharedProfile,
  USER_PROFILE_STORAGE_KEY,
  type SavedCustomer,
  type UserProfile,
} from "../../types/user.ts";

/** Позиції кошика у форматі тіла веб-замовлення: опції повторюються за кількістю опції й страви. */
export function buildOrderItems(items: CartItem[]): WebOrderItemPayload[] {
  return items.map((i) => ({
    variant_id: i.variant.id,
    qty: i.qty,
    option_variant_ids: i.selectedOptions.flatMap((o) =>
      Array(Math.max(1, o.qty || 1) * i.qty).fill(o.option.variant_id),
    ),
  }));
}

/** telegram_id авторизованого клієнта зі збереженого на пристрої профілю (null, якщо його немає). */
export function readStoredTelegramId(): number | null {
  let tgId: number | null = null;
  try {
    const savedProf = localStorage.getItem(USER_PROFILE_STORAGE_KEY);
    if (savedProf) {
      const parsed = JSON.parse(savedProf);
      if (parsed.telegram_id) tgId = Number(parsed.telegram_id);
    }
  } catch {}
  return tgId;
}

/** Запам'ятовує контакти клієнта для швидких наступних замовлень. Збій localStorage лише логується. */
export function rememberCustomer(contacts: SavedCustomer): void {
  try {
    localStorage.setItem(CUSTOMER_STORAGE_KEY, JSON.stringify(contacts));
  } catch (saveErr) {
    console.error("Не вдалося зберегти дані клієнта у localStorage", saveErr);
  }
}

/**
 * Записує на пристрої створене замовлення: останнє й історію, оновлений профіль (списані бонуси,
 * контакти), синхронізує телефон із сервером для авторизованого й сповіщає кабінет та відстеження
 * подією `urban:order_created`. Повертає оновлений профіль. Кидає виняток, якщо localStorage
 * недоступний чи зіпсований: викликач має його перехопити.
 */
export function recordOrderLocally(
  createdOrder: OrderOut,
  contacts: SavedCustomer,
  bonusDiscount: number,
): UserProfile {
  localStorage.setItem(LAST_ORDER_STORAGE_KEY, String(createdOrder.id));
  const savedHist = JSON.parse(
    localStorage.getItem(ORDERS_HISTORY_STORAGE_KEY) || "[]",
  );
  const updated = Array.from(
    new Set([createdOrder.id, ...(Array.isArray(savedHist) ? savedHist : [])]),
  ).slice(0, 10);
  localStorage.setItem(ORDERS_HISTORY_STORAGE_KEY, JSON.stringify(updated));

  // Оновлюємо бонуси: списуємо використані (кешбек буде нараховано сервером після виконання)
  const prevProfStr = localStorage.getItem(USER_PROFILE_STORAGE_KEY);
  const prevProf = prevProfStr ? JSON.parse(prevProfStr) : {};
  const prevBonus = typeof prevProf.bonuses === "number" ? prevProf.bonuses : 0;
  const newBonusBalance = Math.max(0, prevBonus - bonusDiscount);

  const updatedProf: UserProfile = {
    ...prevProf,
    name: contacts.name,
    phone: contacts.phone,
    street: contacts.street,
    house: contacts.house,
    apartment: contacts.apartment,
    telegram_id: createdOrder.telegram_id || prevProf.telegram_id || null,
    bonuses: newBonusBalance,
    client_code:
      prevProf.client_code ||
      (createdOrder.telegram_id ? `UB-${createdOrder.telegram_id}` : undefined),
    // Стан номера й вхід визначає сервер: замовлення без входу акаунта не створює
    is_phone_verified: Boolean(prevProf.is_phone_verified),
    auth_token: prevProf.auth_token,
  };
  saveSharedProfile(updatedProf);

  // Профіль на сервері є лише в того, хто увійшов; баланс бонусів веде сервер
  if (updatedProf.auth_token) {
    void updateWebProfile({
      phone: updatedProf.phone,
      telegram_id: updatedProf.telegram_id,
    }).catch(() => {});
  }

  // Сповіщаємо інші компоненти (кабінет, відстеження) про нове замовлення
  window.dispatchEvent(
    new CustomEvent("urban:order_created", { detail: createdOrder }),
  );

  return updatedProf;
}
