import type { StaffRole } from "@/api/types";

export interface StaffRoleInfo {
  /** Повна назва для вибору в формі. */
  label: string;
  /** Коротка назва для бейджа на картці. */
  badge: string;
  icon: string;
  /** Що саме дає роль (підказка під вибором). */
  hint: string;
  /** Чи входить роль у POS за PIN (кур'єр — ні). */
  hasPos: boolean;
  /** Без закладу офіціант і касир бачили б у POS усі заклади, тож заклад обов'язковий. */
  needsLocation: boolean;
}

export const STAFF_ROLES: Record<StaffRole, StaffRoleInfo> = {
  admin: {
    label: "Головний адміністратор",
    badge: "Адміністратор",
    icon: "👑",
    hint: "Адмін-панель повністю й POS, усі заклади.",
    hasPos: true,
    needsLocation: false,
  },
  manager: {
    label: "Менеджер закладу",
    badge: "Менеджер",
    icon: "👔",
    hint: "Адмін-панель свого закладу (або всіх, якщо заклад не вибрано) і POS.",
    hasPos: true,
    needsLocation: false,
  },
  waiter: {
    label: "Офіціант",
    badge: "Офіціант",
    icon: "🍽️",
    hint: "Лише POS-термінал свого закладу, вхід за PIN.",
    hasPos: true,
    needsLocation: true,
  },
  cashier: {
    label: "Касир",
    badge: "Касир",
    icon: "💳",
    hint: "Лише POS-термінал свого закладу, вхід за PIN.",
    hasPos: true,
    needsLocation: true,
  },
  courier: {
    label: "Кур'єр",
    badge: "Кур'єр",
    icon: "🛵",
    hint: "Позначка в штаті: без доступу до адмін-панелі й каси, PIN не потрібен.",
    hasPos: false,
    needsLocation: false,
  },
};

/** Порядок ролей у списках і випадних меню. */
export const STAFF_ROLE_ORDER: StaffRole[] = ["admin", "manager", "waiter", "cashier", "courier"];
