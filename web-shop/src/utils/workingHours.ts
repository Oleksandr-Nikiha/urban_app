/**
 * Робочий час закладу та доставки. Години беруться з конфігу бренду
 * (brand.hours), час рахується в зоні Europe/Kyiv.
 */
import { brand, venueHours } from "../brand/index.ts";

export interface WorkingHoursInfo {
  isOpen: boolean;
  isBakeryOpen: boolean; // для зворотної сумісності
  isDeliveryOpen: boolean;
  currentKyivTime: string;
  statusText: string;
  shortStatusText: string;
  badgeColor: "emerald" | "amber" | "rose";
  checkoutNotice: string | null;
}

/** "10:30" -> 630 */
function toMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + (m || 0);
}

export function getWorkingHoursInfo(): WorkingHoursInfo {
  const { opens, closes, deliveryOpens, deliveryCloses } = brand.hours;
  const { openPhrase, hoursLabel } = brand.venueNoun;
  try {
    const now = new Date();
    const kyivDateStr = now.toLocaleString("en-US", { timeZone: "Europe/Kyiv" });
    const kyivDate = new Date(kyivDateStr);

    const hours = kyivDate.getHours();
    const minutes = kyivDate.getMinutes();
    const current = hours * 60 + minutes;

    const timeFormatted = `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`;

    const isOpen = current >= toMinutes(opens) && current < toMinutes(closes);
    const isDeliveryOpen = current >= toMinutes(deliveryOpens) && current < toMinutes(deliveryCloses);

    if (isOpen && isDeliveryOpen) {
      return {
        isOpen: true,
        isBakeryOpen: true,
        isDeliveryOpen: true,
        currentKyivTime: timeFormatted,
        statusText: "Відчинено • Доставка та самовивіз працюють",
        shortStatusText: `Відчинено до ${closes}`,
        badgeColor: "emerald",
        checkoutNotice: null,
      };
    }

    if (isOpen && !isDeliveryOpen) {
      const deliveryLater = current < toMinutes(deliveryOpens);
      return {
        isOpen: true,
        isBakeryOpen: true,
        isDeliveryOpen: false,
        currentKyivTime: timeFormatted,
        statusText: deliveryLater
          ? `${openPhrase} • Доставка розпочнеться о ${deliveryOpens}`
          : `${openPhrase} • Доставка вже не працює`,
        shortStatusText: deliveryLater ? `Самовивіз (доставка з ${deliveryOpens})` : "Лише самовивіз",
        badgeColor: "amber",
        checkoutNotice: `Зверніть увагу: кур'єрська доставка працює з ${deliveryOpens} до ${deliveryCloses}. Самовивіз доступний прямо зараз!`,
      };
    }

    return {
      isOpen: false,
      isBakeryOpen: false,
      isDeliveryOpen,
      currentKyivTime: timeFormatted,
      statusText: `Зачинено до ${opens} • Приймаємо передзамовлення`,
      shortStatusText: `Зачинено (до ${opens})`,
      badgeColor: "amber",
      checkoutNotice: `${hoursLabel} зараз не працює (працюємо щодня з ${opens} до ${closes}). Ваше замовлення буде прийнято як передзамовлення та приготовлено на відкриття!`,
    };
  } catch {
    return {
      isOpen: true,
      isBakeryOpen: true,
      isDeliveryOpen: true,
      currentKyivTime: "",
      statusText: `Щодня ${venueHours}`,
      shortStatusText: `Щодня ${venueHours}`,
      badgeColor: "emerald",
      checkoutNotice: null,
    };
  }
}
