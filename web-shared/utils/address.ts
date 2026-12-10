/**
 * Єдиний парсер і форматер адрес доставки (сумісний із форматом Telegram Mini App).
 * Формат: "м. Київ, <вулиця>, буд. <будинок>, кв. <квартира>"
 */

export interface ParsedAddress {
  street: string;
  house: string;
  apartment: string;
}

export function parseAddressString(raw?: string | null): ParsedAddress {
  if (!raw || !raw.trim()) {
    return { street: "", house: "", apartment: "" };
  }

  let rest = raw.trim();

  // Прибираємо префікс міста ("м. Київ,", "Київ,")
  rest = rest.replace(/^(?:м\.?\s*)?Київ\s*,?\s*/i, "");

  let house = "";
  const houseMatch = rest.match(
    /(?:,\s*|\s+|^)(?:буд\.?|будинок|д\.?)\s*([0-9a-zA-Zа-яА-ЯіїєґІЇЄҐ/-]+)/i,
  );
  if (houseMatch) {
    house = houseMatch[1].trim();
    rest = rest.replace(houseMatch[0], " ");
  }

  let apartment = "";
  const aptMatch = rest.match(
    /(?:,\s*|\s+|^)(?:кв\.?\/офіс|кв\.?|квартира|офіс)\s*([0-9a-zA-Zа-яА-ЯіїєґІЇЄҐ/-]+)/i,
  );
  if (aptMatch) {
    apartment = aptMatch[1].trim();
    rest = rest.replace(aptMatch[0], " ");
  }

  // Прибираємо поверх, якщо він був у рядку з TMA ("пов. 2")
  rest = rest.replace(/(?:,\s*|\s+|^)(?:пов\.?|поверх)\s*[0-9a-zA-Zа-яА-ЯіїєґІЇЄҐ/-]+/gi, " ");

  const street = rest
    .replace(/\s*,\s*/g, ", ")
    .replace(/^[,\s]+|[,\s]+$/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();

  return { street, house, apartment };
}

export function formatWebAddress(
  street: string,
  house?: string | null,
  apartment?: string | null,
  city = "Київ",
): string {
  const parsed = parseAddressString(street);
  const cleanStreet = parsed.street || street.trim();
  const cleanHouse = (house || "").trim() || parsed.house;
  const cleanApt = (apartment || "").trim() || parsed.apartment;

  if (!cleanStreet) {
    return "";
  }

  let formatted = `м. ${city}, ${cleanStreet}`;
  if (cleanHouse) {
    formatted += `, буд. ${cleanHouse}`;
  }
  if (cleanApt) {
    formatted += `, кв. ${cleanApt}`;
  }
  return formatted;
}
