/**
 * Генерація <head> для index.html з конфігу бренду (SEO, Open Graph, schema.org, кольори).
 * Викликається з vite.config.ts під час збірки, у браузер не потрапляє.
 */
import type { BrandConfig, BrandTheme } from "./types.ts";

function esc(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

const THEME_VARS: Record<keyof Omit<BrandTheme, "glowPrimaryRgb" | "glowSecondaryRgb">, string> = {
  accent: "--brand-accent",
  accentLight: "--brand-accent-light",
  accentDark: "--brand-accent-dark",
  onAccent: "--brand-on-accent",
  accentSoft: "--brand-accent-soft",
  accentGradientFrom: "--brand-accent-gradient-from",
  secondary: "--brand-secondary",
  secondaryDark: "--brand-secondary-dark",
  secondaryText: "--brand-secondary-text",
  secondaryTextStrong: "--brand-secondary-text-strong",
  secondaryBorder: "--brand-secondary-border",
  careersGradientTo: "--brand-careers-gradient-to",
};

export function renderThemeVars(theme: BrandTheme): string {
  const vars = Object.entries(THEME_VARS)
    .map(([key, cssVar]) => `${cssVar}: ${theme[key as keyof typeof THEME_VARS]};`)
    .concat([
      `--brand-glow-primary: ${theme.glowPrimaryRgb};`,
      `--brand-glow-secondary: ${theme.glowSecondaryRgb};`,
    ])
    .join(" ");
  return `<style>:root { ${vars} }</style>`;
}

export function renderBrandHead(brand: BrandConfig): string {
  const { seo } = brand;
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": seo.schemaType,
    name: brand.name,
    image: seo.ogImage,
    "@id": brand.siteUrl,
    url: brand.siteUrl,
    telephone: brand.phone.tel,
    priceRange: "₴₴",
    servesCuisine: seo.servesCuisine,
    address: {
      "@type": "PostalAddress",
      streetAddress: brand.address.street,
      addressLocality: brand.address.city,
      addressRegion: brand.address.city,
      postalCode: brand.address.postalCode,
      addressCountry: "UA",
    },
    openingHoursSpecification: [
      {
        "@type": "OpeningHoursSpecification",
        dayOfWeek: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        opens: brand.hours.opens,
        closes: brand.hours.closes,
      },
    ],
    hasMenu: `${brand.siteUrl}#menu`,
  };

  return `<title>${esc(seo.title)}</title>
    <meta name="description" content="${esc(seo.description)}" />
    <meta name="keywords" content="${esc(seo.keywords)}" />
    <meta name="author" content="${esc(brand.name)}" />
    <meta name="robots" content="index, follow" />
    <link rel="canonical" href="${esc(brand.siteUrl)}" />
    <meta name="apple-mobile-web-app-title" content="${esc(brand.shortName)}" />
    <meta property="og:type" content="website" />
    <meta property="og:locale" content="uk_UA" />
    <meta property="og:site_name" content="${esc(brand.name)}" />
    <meta property="og:url" content="${esc(brand.siteUrl)}" />
    <meta property="og:title" content="${esc(seo.ogTitle)}" />
    <meta property="og:description" content="${esc(seo.ogDescription)}" />
    <meta property="og:image" content="${esc(seo.ogImage)}" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta property="og:image:alt" content="${esc(seo.ogImageAlt)}" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="${esc(seo.twitterTitle)}" />
    <meta name="twitter:description" content="${esc(seo.twitterDescription)}" />
    <meta name="twitter:image" content="${esc(seo.ogImage)}" />
    <script type="application/ld+json">${JSON.stringify(jsonLd).replace(/</g, "\\u003c")}</script>`;
}
