import type { BrandConfig } from "../../src/brand/types.ts";

const UNSPLASH_CROISSANT = "https://images.unsplash.com/photo-1555507036-ab1f4038808a";

const brand: BrandConfig = {
  id: "croissants",

  locationId: 2,
  orderSource: "web_croissants",
  cartStorageKey: "urban_croissants_cart_v1",
  deliveryCity: "Київ",

  basePath: "/urban-bites/cafe/",
  siteUrl: "https://urbanbites.ua/croissant/",

  name: "Urban Bakery & Coffee",
  shortName: "Urban Bakery",
  tagline: "Artisan Bread & Specialty Coffee",
  slogan: "Перша пекарня задоволення",
  emoji: "🥐",
  venueNoun: {
    aboutNav: "Про пекарню",
    aboutNavMobile: "Про пекарню",
    hoursLabel: "Пекарня",
    openPhrase: "Пекарня відчинена",
    genitive: "нашої пекарні",
    kitchenOf: "кухню пекарні",
  },

  phone: { display: "+380 (44) 222-00-22", tel: "+380442220022" },
  address: {
    city: "Київ",
    street: "вул. Велика Васильківська, 24",
    postalCode: "01004",
    mapsUrl: "https://maps.app.goo.gl/jeX4BLChZar5k1so6",
  },
  // ПРИПУЩЕННЯ: у старому сайті тут стояло просто https://instagram.com
  instagram: { url: "https://instagram.com", handle: "@urbanbakery.coffee" },
  hours: { opens: "08:00", closes: "21:00", deliveryOpens: "10:00", deliveryCloses: "21:00" },
  freeDeliveryFrom: 250,

  network: {
    name: "Urban Bites",
    loyaltyName: "URBAN CLUB",
    homeUrl: "/urban-bites/",
    partnershipUrl: "/urban-bites/#partnership",
    partnershipLabel: "Кав'ярням / Співпраця",
    offerUrl: "/urban-bites/#offer",
    careersFormUrl:
      "https://docs.google.com/forms/d/e/1FAIpQLSd89y1NvhZNHfuzBynttut1wk58yS1tmyK8VtkHcKnt3k56QA/viewform?usp=sf_link",
    footerTitle: "Urban Bites & Партнерам",
    siblings: [{ href: "/urban-bites/restaurants/", label: "Urban Pizza & Sushi", emoji: "🍕" }],
  },

  theme: {
    accent: "#E69A38",
    accentLight: "#E69A38",
    accentDark: "#D48927",
    onAccent: "#0F1115",
    accentSoft: "#241A12",
    accentGradientFrom: "#C68B59",
    // У пекарні немає другого фірмового кольору: нейтральний графіт
    secondary: "#2A313C",
    secondaryDark: "#252A34",
    secondaryText: "#CBD5E1",
    secondaryTextStrong: "#F1F5F9",
    secondaryBorder: "#FFFFFF",
    careersGradientTo: "#241A12",
    glowPrimaryRgb: "230, 154, 56",
    glowSecondaryRgb: "198, 139, 89",
  },
  categoryTones: [{ pattern: "круасан|croissant", tone: "accent" }],
  images: {
    hero: `${UNSPLASH_CROISSANT}?auto=format&fit=crop&w=1000&q=80`,
    heroAlt: "Свіжі круасани Urban Bakery & Coffee",
    productFallback: `${UNSPLASH_CROISSANT}?auto=format&fit=crop&w=600&q=80`,
    about: [
      {
        src: "https://images.unsplash.com/photo-1549931319-a545dcf3bc73?auto=format&fit=crop&w=600&q=80",
        alt: "Круасани Urban Bakery",
      },
      {
        src: "https://images.unsplash.com/photo-1509440159596-0249088772ff?auto=format&fit=crop&w=600&q=80",
        alt: "Кава та випічка",
      },
    ],
  },

  texts: {
    badgeEmoji: "🥐",
    heroBadge: "Свіжі круасани, артизанський хліб, спешелті-кава",
    heroTitleLines: ["Свіжі круасани,", "артизанський хліб", "та спешелті-кава"],
    heroDescription:
      "Сучасна міська пекарня та спешелті-кав'ярня у серці Києва. Щодня з 08:00 випікаємо великі листкові круасани з солодкими та ситними начинками, крафтовий хліб та варимо добірну каву.",
    heroFeatures: [
      { emoji: "🧈", title: "100% масло", subtitle: "Листкове тісто власної випічки" },
      { emoji: "🛵", title: "від 250 ₴", subtitle: "Безкоштовна доставка" },
      { emoji: "⏰", title: "08:00 – 21:00", subtitle: "Щодня без вихідних" },
    ],
    heroFloatingCard: {
      emoji: "🥖",
      title: "Крафтовий хліб",
      subtitle: "На натуральній заквасці",
      tone: "neutral",
    },
    heroCornerBadge: "Улюблена пекарня столиці",
    aboutBadge: "Перша пекарня задоволення",
    aboutTitle: "Urban Bakery & Coffee — справжня майстерня смаку",
    aboutParagraphs: [
      "– це сучасна міська пекарня та кав'ярня, що входить до гастрономічної родини Urban Bites разом із Urban Pizza & Sushi.",
      "Наша команда втілює культуру чесної випічки: добірне борошно, натуральна закваска, 100% вершкове масло та авторська обсмажка кавових зерен. Що б ви не обрали – хрусткий мигдалевий круасан, ситний сендвіч на крафтовому багеті чи ніжний десерт – це завжди безкомпромісна якість та щира турбота про гостя.",
      "Ми створюємо простір затишку у динамічному Києві: завітайте на ранкову каву, візьміть свіжу випічку додому або замовляйте швидку доставку по місту.",
    ],
    aboutFacts: [
      { title: "м. Київ", subtitle: "Велика Васильківська, 24" },
      { title: "від 250 ₴", subtitle: "Безкоштовна доставка" },
      { title: "08:00", subtitle: "Свіжа випічка щоранку" },
      { title: "100%", subtitle: "Натуральне масло" },
    ],
    footerDescription:
      "Справжня майстерня смаку у Києві. Щодня випікаємо великі хрусткі круасани, свіжу випічку, бенто-піци та варимо ароматну specialty каву.",
    deliveryTitle: "Швидко та смачно",
    deliveryDescription:
      "Насолоджуйтесь хрусткими круасанами та гарячими стравами вдома, в офісі чи на прогулянці",
    pickupTitle: "Самовивіз без черги",
    pickupNote: "Приготуємо свіжим до вашого приходу!",
    deliveryClosing: "Безпечно, прозоро та швидко.",
    searchPlaceholder: "Пошук круасанів, кави...",
    emptyCart: "Оберіть хрусткі круасани, свіжу випічку або спешелті-каву у нашому меню",
    orderDelivering: "Ваші хрусткі круасани та напої прямують за вказаною адресою в термосумці.",
    orderCooking: {
      title: "Випікається на кухні 👨‍🍳🔥",
      desc: "Наші пекарі готують великі хрусткі круасани та ваші страви прямо зараз.",
    },
    orderReadyDelivery: "Страви свіжоспечені та чекають передачі в доставку.",
    thanks: "Бажаємо приємного смаку та гарного настрою!",
    phoneExample: "+380 44 222 00 22",
    addressPlaceholder: "Напр. м. Київ, вул. Велика Васильківська, 24, офіс 5",
  },

  seo: {
    title: "Urban Bakery & Coffee — Пекарня задоволення у Києві | Свіжі круасани, кава та випічка",
    description:
      "Urban Bakery & Coffee — справжня майстерня смаку у Києві. Великі хрусткі круасани, авторська specialty кава та свіжа випічка. вул. Велика Васильківська, 24.",
    keywords:
      "круасани київ, пекарня київ, свіжа випічка київ, кава київ, urban bakery, урбан бейкері, urban bites",
    ogTitle: "Urban Bakery & Coffee — Свіжі круасани та спешелті-кава у Києві",
    ogDescription:
      "Свіжі круасани, артизанський хліб, спешелті-кава. Безкоштовна доставка по Києву від 250 ₴ або самовивіз на вул. Велика Васильківська, 24.",
    ogImage: `${UNSPLASH_CROISSANT}?auto=format&fit=crop&w=1200&h=630&q=85`,
    ogImageAlt: "Свіжі круасани Urban Bakery & Coffee",
    twitterTitle: "Urban Bakery & Coffee — Пекарня та кава у Києві",
    twitterDescription: "Свіжі круасани, артизанський хліб, спешелті-кава. Замовляйте онлайн у Києві.",
    schemaType: "Bakery",
    servesCuisine: "Пекарня, Круасани, Артизанський хліб, Спешелті-кава, Десерти",
  },
};

export default brand;
