import type { BrandConfig } from "../../src/brand/types.ts";

const UNSPLASH_PIZZA = "https://images.unsplash.com/photo-1513104890138-7c749659a591";

const brand: BrandConfig = {
  id: "pizza",

  locationId: 1,
  orderSource: "web_pizza",
  cartStorageKey: "urban_pizza_cart_v1",
  deliveryCity: "Київ",

  basePath: "/urban-bites/restaurants/",
  siteUrl: "https://urbanbites.ua/pizza/",

  name: "Urban Pizza & Sushi",
  shortName: "Urban Pizza",
  tagline: "Wood Fired Pizza & Craft Sushi",
  slogan: "Неаполітанська піца, авторські роли, сучасний стрітфуд",
  emoji: "🍕",
  venueNoun: {
    aboutNav: "Про заклад",
    aboutNavMobile: "Про ресторан",
    hoursLabel: "Заклад",
    openPhrase: "Заклад відчинений",
    genitive: "нашого закладу",
    kitchenOf: "кухню ресторану",
  },

  phone: { display: "+380 (44) 222-00-11", tel: "+380442220011" },
  address: {
    city: "Київ",
    street: "вул. Набережна, 12",
    postalCode: "01001",
    mapsUrl: "https://maps.app.goo.gl/BRLZFuPRPjxBUq3M9",
  },
  instagram: { url: "https://www.instagram.com/urbanpizza.sushi/", handle: "@urbanpizza.sushi" },
  hours: { opens: "10:30", closes: "21:30", deliveryOpens: "10:30", deliveryCloses: "21:30" },
  freeDeliveryFrom: 250,

  network: {
    name: "Urban Bites",
    loyaltyName: "URBAN CLUB",
    homeUrl: "/urban-bites/",
    partnershipUrl: "/urban-bites/#partnership",
    partnershipLabel: "Партнерство & Франшиза",
    offerUrl: "/urban-bites/#offer",
    careersFormUrl:
      "https://docs.google.com/forms/d/e/1FAIpQLSd89y1NvhZNHfuzBynttut1wk58yS1tmyK8VtkHcKnt3k56QA/viewform?usp=sf_link",
    footerTitle: "Urban Bites & Мережа",
    siblings: [{ href: "/urban-bites/cafe/", label: "Urban Bakery & Coffee", emoji: "🥐" }],
  },

  theme: {
    accent: "#D34528",
    accentLight: "#E2583E",
    accentDark: "#B8351B",
    onAccent: "#FFFFFF",
    accentSoft: "#251512",
    accentGradientFrom: "#D34528",
    secondary: "#1E3A2F",
    secondaryDark: "#152820",
    secondaryText: "#6EE7B7",
    secondaryTextStrong: "#34D399",
    secondaryBorder: "#10B981",
    careersGradientTo: "#12241E",
    glowPrimaryRgb: "211, 69, 40",
    glowSecondaryRgb: "30, 58, 47",
  },
  categoryTones: [
    { pattern: "суші|рол|сет|sushi|roll", tone: "secondary" },
    { pattern: "піц|pizza", tone: "accent" },
  ],
  images: {
    hero: `${UNSPLASH_PIZZA}?auto=format&fit=crop&w=1000&q=80`,
    heroAlt: "Гаряча піца Urban Pizza",
    productFallback: `${UNSPLASH_PIZZA}?auto=format&fit=crop&w=600&q=80`,
    about: [
      { src: `${UNSPLASH_PIZZA}?auto=format&fit=crop&w=600&q=80`, alt: "Піца Urban Pizza" },
      {
        src: "https://images.unsplash.com/photo-1579871494447-9811cf80d66c?auto=format&fit=crop&w=600&q=80",
        alt: "Суші та роли Urban Sushi",
      },
    ],
  },

  texts: {
    badgeEmoji: "🍕🍣",
    heroBadge: "Неаполітанська піца, авторські роли, сучасний стрітфуд • Київ",
    heroTitleLines: ["Гаряча піца,", "авторські роли", "та сучасний стрітфуд"],
    heroDescription:
      "Справжня неаполітанська піца, великі авторські суші-сети з охолодженим лососем, крафтові бургери та боули.",
    heroFeatures: [
      { emoji: "🍕", title: "Пишне тісто", subtitle: "48 год холодної ферментації" },
      { emoji: "🍣", title: "Свіжий лосось", subtitle: "Тільки охолоджена риба" },
      { emoji: "🛵", title: "від 250 ₴", subtitle: "Безкоштовна доставка" },
    ],
    heroFloatingCard: {
      emoji: "🍣",
      title: "Авторські роли та сети",
      subtitle: "Щедра порція лосося та сиру",
      tone: "secondary",
    },
    heroCornerBadge: "Улюблена доставка міста",
    aboutBadge: "Неаполітанська піца • Авторські роли • Стрітфуд",
    aboutTitle: "Urban Pizza & Sushi — смак великого міста в один клік",
    aboutParagraphs: [
      "– це флагманський заклад мережі Urban Bites, який щодня дарує радість смаку жителям та гостям Києва.",
      "Наша піца готується на авторському тісті з 48-годинною холодною ферментацією, що робить бортики неймовірно легкими та хрусткими. А для суші та ролів ми використовуємо виключно охолоджений норвезький лосось, добірний рис та преміальний крем-сир.",
      "Ми цінуємо ваш час, тому гарантуємо швидку доставку гарячих страв у спеціальних термосумках безпосередньо до ваших дверей або швидку видачу замовлення на самовивіз.",
    ],
    aboutFacts: [
      { title: "48 годин", subtitle: "Ферментація тіста" },
      { title: "від 250 ₴", subtitle: "Безкоштовна доставка" },
      { title: "100%", subtitle: "Свіжий лосось" },
      { title: "10:30–21:30", subtitle: "Щодня без вихідних" },
    ],
    footerDescription:
      "Справжня італійська піца на фірмовому тісті, авторські роли з щедрим шаром лосося, крафтові бургери та боули. Доставляємо гарячим по Києву.",
    deliveryTitle: "Швидко та гаряче",
    deliveryDescription:
      "Насолоджуйтесь гарячою піцою, свіжими суші-сетами та бургер-боулами вдома або в офісі",
    pickupTitle: "Самовивіз зі знижкою",
    pickupNote: "Приготуємо гарячим точно на зазначений час!",
    deliveryClosing: "Зручно, прозоро та швидко.",
    searchPlaceholder: "Пошук піци, ролів, бургерів...",
    emptyCart: "Оберіть гарячу піцу, свіжі роли або соковитий бургер у нашому меню",
    orderDelivering: "Ваша гаряча піца та свіжі роли прямують за вказаною адресою в термосумці.",
    orderCooking: {
      title: "Готується на кухні 👨‍🍳🔥",
      desc: "Наші піцайоло та сушисти готують ваше замовлення прямо зараз.",
    },
    orderReadyDelivery: "Страви свіжоприготовані та чекають передачі в доставку.",
    thanks: "Бажаємо смачного та чудового настрою!",
    phoneExample: "+380 93 112 77 33",
    addressPlaceholder: "Напр. м. Київ, вул. Набережна, 12, офіс 4",
  },

  seo: {
    title: "Urban Pizza & Sushi — Доставка піци, суші та бургерів у Києві | Гаряча піца та свіжі сети",
    description:
      "Urban Pizza & Sushi — швидка доставка піци на пухкому тісті, свіжих суші-сетів з охолодженим лососем, бургерів та закусок у Києві. вул. Набережна, 12.",
    keywords:
      "піца київ, суші київ, доставка піци київ, urban pizza, урбан піца, бургери київ, ролли київ, urban bites",
    ogTitle: "Urban Pizza & Sushi — Неаполітанська піца, авторські роли, сучасний стрітфуд у Києві",
    ogDescription:
      "Гаряча неаполітанська піца на дровах, авторські роли зі свіжим лососем та крафтові бургери. Безкоштовна доставка по Києву від 250 ₴!",
    ogImage: `${UNSPLASH_PIZZA}?auto=format&fit=crop&w=1200&h=630&q=85`,
    ogImageAlt: "Гаряча апетитна піца Urban Pizza",
    twitterTitle: "Urban Pizza & Sushi — Доставка у Києві",
    twitterDescription:
      "Гаряча неаполітанська піца, авторські роли та соковиті бургери. Доставка та самовивіз у Києві.",
    schemaType: "Restaurant",
    servesCuisine: "Неаполітанська піца, Авторські роли, Суші, Бургери, Стрітфуд",
  },
};

export default brand;
