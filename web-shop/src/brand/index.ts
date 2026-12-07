/**
 * Активний бренд сайту. Який саме — вирішує збірка (змінна BRAND, див. vite.config.ts).
 * Компоненти імпортують `brand` звідси і не знають, піца це чи пекарня.
 */
import brand from "virtual:brand";
import type { BrandConfig } from "./types.ts";

export { brand };
export type { BrandConfig };

/** Тон категорії меню за її назвою (для кольорових бейджів/кнопок). */
export function categoryTone(categoryName: string | null | undefined): "accent" | "secondary" | null {
  if (!categoryName) return null;
  for (const rule of brand.categoryTones) {
    if (new RegExp(rule.pattern, "i").test(categoryName)) return rule.tone;
  }
  return null;
}

/** "10:30 – 21:30" */
export function formatHours(opens: string, closes: string, sep = " – "): string {
  return `${opens}${sep}${closes}`;
}

export const venueHours = formatHours(brand.hours.opens, brand.hours.closes);
export const deliveryHours = formatHours(brand.hours.deliveryOpens, brand.hours.deliveryCloses);
export const fullAddress = `м. ${brand.address.city}, ${brand.address.street}`;
