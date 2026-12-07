"""Централізований парсинг і форматування адрес доставки для API, сайтів, бота та TMA."""

import re


def parse_address_string(
    raw: str | None,
) -> tuple[str | None, str | None, str | None, str | None, str | None]:
    """Розбирає плоский рядок адреси на (city, street, house, floor, apartment)."""
    if not raw or not raw.strip():
        return None, None, None, None, None

    rest = raw.strip()
    city: str | None = "Київ"

    city_match = re.match(r"^(?:м\.?\s*)?([А-ЯІЇЄҐа-яіїєґ'-]+)\s*,\s*", rest)
    if city_match:
        city = city_match.group(1).strip()
        rest = rest[city_match.end() :]

    house: str | None = None
    house_match = re.search(
        r"(?:,\s*|\s+|^)(?:буд\.?|будинок|д\.?)\s*([0-9a-zA-Zа-яА-ЯіїєґІЇЄҐ/-]+)",
        rest,
        flags=re.IGNORECASE,
    )
    if house_match:
        house = house_match.group(1).strip()
        rest = rest.replace(house_match.group(0), " ", 1)

    floor: str | None = None
    floor_match = re.search(
        r"(?:,\s*|\s+|^)(?:пов\.?|поверх)\s*([0-9a-zA-Zа-яА-ЯіїєґІЇЄҐ/-]+)",
        rest,
        flags=re.IGNORECASE,
    )
    if floor_match:
        floor = floor_match.group(1).strip()
        rest = rest.replace(floor_match.group(0), " ", 1)

    apartment: str | None = None
    apt_match = re.search(
        r"(?:,\s*|\s+|^)(?:кв\.?\/офіс|кв\.?|квартира|офіс)\s*([0-9a-zA-Zа-яА-ЯіїєґІЇЄҐ/-]+)",
        rest,
        flags=re.IGNORECASE,
    )
    if apt_match:
        apartment = apt_match.group(1).strip()
        rest = rest.replace(apt_match.group(0), " ", 1)

    street_clean = re.sub(r"\s*,\s*", ", ", rest)
    street_clean = re.sub(r"^[,\s]+|[,\s]+$", "", street_clean)
    street_clean = re.sub(r"\s{2,}", " ", street_clean).strip()
    street: str | None = street_clean or None

    return city, street, house, floor, apartment


def format_delivery_address(
    city: str | None = None,
    street: str | None = None,
    house: str | None = None,
    floor: str | None = None,
    apartment: str | None = None,
) -> str | None:
    """Формує канонічний рядок: 'м. Київ, <вулиця>, буд. <буд>, пов. <пов>, кв. <кв>'."""
    clean_street = (street or "").strip()
    if not clean_street:
        return None

    # Якщо у street випадково передали вже сформований рядок — нормалізуємо
    if "буд." in clean_street.lower() or clean_street.lower().startswith("м."):
        p_city, p_street, p_house, p_floor, p_apt = parse_address_string(clean_street)
        clean_street = p_street or clean_street
        city = city or p_city
        house = house or p_house
        floor = floor or p_floor
        apartment = apartment or p_apt

    clean_city = (city or "").strip() or "Київ"
    parts = [f"м. {clean_city}", clean_street]
    if house and house.strip():
        parts.append(f"буд. {house.strip()}")
    if floor and floor.strip():
        parts.append(f"пов. {floor.strip()}")
    if apartment and apartment.strip():
        parts.append(f"кв. {apartment.strip()}")
    return ", ".join(parts)


def resolve_address(
    delivery_address: str | None = None,
    city: str | None = None,
    street: str | None = None,
    house: str | None = None,
    floor: str | None = None,
    apartment: str | None = None,
) -> tuple[str | None, str | None, str | None, str | None, str | None, str | None]:
    """Повертає (canonical_delivery_address, city, street, house, floor, apartment)."""
    has_structured = any(
        val and val.strip() for val in (street, house, floor, apartment)
    )
    if has_structured:
        p_city, p_street, p_house, p_floor, p_apt = parse_address_string(delivery_address)
        r_city = (city or "").strip() or p_city or "Київ"
        r_street = (street or "").strip() or p_street
        r_house = (house or "").strip() or p_house
        r_floor = (floor or "").strip() or p_floor
        r_apt = (apartment or "").strip() or p_apt
        canonical = format_delivery_address(r_city, r_street, r_house, r_floor, r_apt)
        return canonical, r_city, r_street, r_house, r_floor, r_apt

    if delivery_address and delivery_address.strip():
        p_city, p_street, p_house, p_floor, p_apt = parse_address_string(delivery_address)
        canonical = (
            format_delivery_address(p_city, p_street, p_house, p_floor, p_apt)
            or delivery_address.strip()
        )
        return canonical, p_city, p_street, p_house, p_floor, p_apt

    return None, None, None, None, None, None
