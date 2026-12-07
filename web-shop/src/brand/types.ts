/**
 * Опис бренду (закладу) для сайту web-shop.
 *
 * Один і той самий код сайту обслуговує різні заклади: усе, що відрізняє
 * один заклад від іншого (назви, контакти, тексти, кольори, лого), живе
 * у файлі brands/<id>/brand.ts. Який бренд збирати, задає змінна BRAND
 * (див. vite.config.ts). Логотипи та SEO-файли лежать у brands/<id>/public.
 */

/** Пара «показати / набрати» для телефону. */
export interface BrandPhone {
  /** Як показувати людині: "+380 (44) 222-00-11" */
  display: string;
  /** Для посилання tel:, без пробілів: "+380442220011" */
  tel: string;
}

/** Невеликий блок «емодзі + заголовок + підпис» (переваги, факти). */
export interface BrandFeature {
  emoji?: string;
  title: string;
  subtitle: string;
}

export interface BrandLink {
  href: string;
  label: string;
  emoji?: string;
}

/**
 * Кольори бренду. Потрапляють у CSS-змінні --brand-* і далі в Tailwind-класи
 * bg-accent, text-accent-light, bg-secondary тощо (див. src/index.css).
 */
export interface BrandTheme {
  /** Основний колір кнопок і активних станів */
  accent: string;
  /** Світліший відтінок для тексту/обводок на темному фоні */
  accentLight: string;
  /** Темніший відтінок для hover */
  accentDark: string;
  /** Колір тексту поверх суцільного accent-фону */
  onAccent: string;
  /** Темний «підкладковий» відтінок accent (бейджі на фото) */
  accentSoft: string;
  /** Початок градієнта прогрес-бару */
  accentGradientFrom: string;
  /** Другий фірмовий колір (у піци — «норі» для суші) */
  secondary: string;
  secondaryDark: string;
  /** Текст у secondary-елементах */
  secondaryText: string;
  /** Яскравіший текст у secondary-елементах */
  secondaryTextStrong: string;
  /** Колір обводки secondary-елементів (використовується з прозорістю) */
  secondaryBorder: string;
  /** Нижній колір градієнта блоку «Кар'єра» */
  careersGradientTo: string;
  /** Фонові «плями» сторінки: rgb-трійки, напр. "211, 69, 40" */
  glowPrimaryRgb: string;
  glowSecondaryRgb: string;
}

/** Підсвітка категорій меню за назвою (регулярний вираз, без урахування регістру). */
export interface BrandCategoryTone {
  pattern: string;
  tone: "accent" | "secondary";
}

export interface BrandConfig {
  /** Технічний id бренду, збігається з назвою папки brands/<id> */
  id: string;

  // --- Інтеграція з бекендом ---
  /** id закладу (locations.id) в API */
  locationId: number;
  /** Значення source у замовленні з сайту (web_pizza, web_croissants, ...) */
  orderSource: string;
  /** Ключ localStorage для кошика */
  cartStorageKey: string;
  /** Місто для довідника адрес доставки */
  deliveryCity: string;

  // --- Адреси сайту ---
  /** Шлях, під яким сайт відкривається за проксі (vite base) */
  basePath: string;
  /** Публічна адреса сайту (для canonical, OG, sitemap) */
  siteUrl: string;

  // --- Хто ми ---
  name: string;
  /** Коротка назва для іконки на телефоні */
  shortName: string;
  /** Підпис англійською під лого у футері */
  tagline: string;
  /** Короткий опис-слоган (бейджі, футер) */
  slogan: string;
  /** Головне емодзі бренду (кнопки, порожній кошик) */
  emoji: string;
  /** Як називати заклад у текстах */
  venueNoun: {
    /** «Про заклад», «Про пекарню» */
    aboutNav: string;
    /** «Про ресторан» у мобільному меню */
    aboutNavMobile: string;
    /** «Заклад», «Пекарня» — підпис до годин роботи */
    hoursLabel: string;
    /** «Заклад відчинений», «Пекарня відчинена» */
    openPhrase: string;
    /** «нашого закладу», «нашої пекарні» */
    genitive: string;
    /** «кухню ресторану», «кухню пекарні» */
    kitchenOf: string;
  };

  // --- Контакти ---
  phone: BrandPhone;
  address: {
    city: string;
    /** "вул. Набережна, 12" */
    street: string;
    postalCode: string;
    mapsUrl: string;
  };
  instagram: { url: string; handle: string };
  hours: {
    /** "10:30" */
    opens: string;
    closes: string;
    deliveryOpens: string;
    deliveryCloses: string;
  };
  /** Сума замовлення, від якої доставка безкоштовна, ₴ */
  freeDeliveryFrom: number;

  // --- Мережа (група закладів) ---
  network: {
    name: string;
    /** Назва програми лояльності */
    loyaltyName: string;
    homeUrl: string;
    partnershipUrl: string;
    partnershipLabel: string;
    offerUrl: string;
    careersFormUrl: string;
    /** Заголовок колонки з посиланнями у футері */
    footerTitle: string;
    /** Посилання на інші заклади мережі */
    siblings: BrandLink[];
  };

  // --- Візуал ---
  theme: BrandTheme;
  categoryTones: BrandCategoryTone[];
  images: {
    hero: string;
    heroAlt: string;
    /** Картинка товару, якщо в нього немає фото */
    productFallback: string;
    about: { src: string; alt: string }[];
  };

  // --- Тексти ---
  texts: {
    /** Емодзі в бейджах Hero та «Про нас» */
    badgeEmoji: string;
    heroBadge: string;
    /** Рядки великого заголовка (переносяться на десктопі) */
    heroTitleLines: string[];
    heroDescription: string;
    /** 3 переваги під заголовком Hero */
    heroFeatures: BrandFeature[];
    heroFloatingCard: BrandFeature & { tone: "accent" | "secondary" | "neutral" };
    heroCornerBadge: string;
    aboutBadge: string;
    aboutTitle: string;
    /** Абзаци блоку «Про нас». Перший починається з назви бренду жирним. */
    aboutParagraphs: string[];
    aboutFacts: BrandFeature[];
    footerDescription: string;
    deliveryTitle: string;
    deliveryDescription: string;
    pickupTitle: string;
    pickupNote: string;
    deliveryClosing: string;
    searchPlaceholder: string;
    emptyCart: string;
    orderDelivering: string;
    orderCooking: { title: string; desc: string };
    orderReadyDelivery: string;
    thanks: string;
    /** Приклад телефону в повідомленні про помилку */
    phoneExample: string;
    /** Приклад адреси в профілі */
    addressPlaceholder: string;
  };

  // --- SEO (index.html) ---
  seo: {
    title: string;
    description: string;
    keywords: string;
    ogTitle: string;
    ogDescription: string;
    ogImage: string;
    ogImageAlt: string;
    twitterTitle: string;
    twitterDescription: string;
    /** schema.org тип: Restaurant, Bakery, CafeOrCoffeeShop... */
    schemaType: string;
    servesCuisine: string;
  };
}
