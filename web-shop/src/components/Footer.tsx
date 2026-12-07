import { brand, deliveryHours, fullAddress, venueHours } from "../brand/index.ts";

export function Footer() {
  const logoSrc = `${import.meta.env.BASE_URL}logo.svg`;

  return (
    <footer
      id="contacts"
      className="bg-[#0B0D10] text-[#94A3B8] pt-16 pb-12 border-t border-white/10"
      style={{
        scrollMarginTop:
          "calc(var(--header-height, 96px) + var(--category-nav-height, 56px) + 16px)",
      }}
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-10 pb-12 border-b border-white/10">
          {/* Колонка 1: Про нас */}
          <div className="md:col-span-5 space-y-4">
            <div className="flex items-center gap-3">
              <img
                src={logoSrc}
                alt={brand.name}
                className="h-12 w-12 rounded-full object-cover shadow-md border border-white/10"
              />
              <div>
                <div className="font-bold text-white text-base leading-tight">
                  {brand.name}
                </div>
                <div className="text-xs text-accent-light font-medium">
                  {brand.tagline}
                </div>
              </div>
            </div>
            <div className="text-xs uppercase text-accent-light tracking-wider font-bold">
              {brand.slogan}
            </div>
            <p className="text-sm text-[#94A3B8] leading-relaxed max-w-sm">
              {brand.texts.footerDescription}
            </p>
            <div className="flex items-center gap-3 pt-2">
              <a
                href={brand.instagram.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-2 bg-[#1A1D24] hover:bg-accent text-white px-3.5 py-2 rounded-xl text-xs font-semibold transition-colors border border-white/10"
              >
                <span>📷</span>
                <span>Instagram: {brand.instagram.handle}</span>
              </a>
            </div>
          </div>

          {/* Колонка 2: Контакти та локація */}
          <div className="md:col-span-4 space-y-3">
            <h3 className="font-display text-lg font-bold text-white">
              Локація та контакти
            </h3>
            <ul className="space-y-2.5 text-sm text-[#CBD5E1]">
              <li className="flex items-start gap-2.5">
                <span>📍</span>
                <div>
                  <a
                    href={brand.address.mapsUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="hover:text-white underline underline-offset-2 transition-colors"
                  >
                    {fullAddress}
                  </a>
                  <div className="text-xs text-[#94A3B8]">На мапі міста</div>
                </div>
              </li>
              <li className="flex items-center gap-2.5">
                <span>{brand.emoji}</span>
                <span>{brand.venueNoun.hoursLabel}: Щодня {venueHours}</span>
              </li>
              <li className="flex items-center gap-2.5">
                <span>🛵</span>
                <span>Доставка: Щодня {deliveryHours} (від {brand.freeDeliveryFrom} ₴ безкоштовно)</span>
              </li>
              <li className="flex items-center gap-2.5">
                <span>📞</span>
                <div>
                  <a
                    href={`tel:${brand.phone.tel}`}
                    className="hover:text-white font-semibold transition-colors"
                  >
                    {brand.phone.display}
                  </a>
                </div>
              </li>
            </ul>
          </div>

          {/* Колонка 3: Мережа Urban Bites & Вакансії */}
          <div className="md:col-span-3 space-y-3">
            <h3 className="font-display text-lg font-bold text-white">
              {brand.network.footerTitle}
            </h3>
            <ul className="space-y-2 text-sm text-[#CBD5E1]">
              {brand.network.siblings.map((link) => (
                <li key={link.href}>
                  <a
                    href={link.href}
                    className="hover:text-white transition-colors flex items-center gap-1.5"
                  >
                    <span>{link.emoji}</span>
                    <span>{link.label}</span>
                  </a>
                </li>
              ))}
              <li>
                <a
                  href={brand.network.homeUrl}
                  className="hover:text-white transition-colors flex items-center gap-1.5"
                >
                  <span>🌐</span>
                  <span>Мережа {brand.network.name}</span>
                </a>
              </li>
              <li>
                <a
                  href={brand.network.partnershipUrl}
                  className="hover:text-white transition-colors flex items-center gap-1.5"
                >
                  <span>🤝</span>
                  <span>{brand.network.partnershipLabel}</span>
                </a>
              </li>
              <li>
                <a
                  href={brand.network.careersFormUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="hover:text-amber-300 text-amber-200 transition-colors flex items-center gap-1.5"
                >
                  <span>💼</span>
                  <span>Вакансії: робота в команді</span>
                </a>
              </li>
              <li className="pt-1">
                <a
                  href={brand.network.offerUrl}
                  className="text-xs text-[#64748B] hover:text-[#94A3B8] underline"
                >
                  Публічний договір (оферта)
                </a>
              </li>
            </ul>
          </div>
        </div>

        {/* Нижній копірайт */}
        <div className="pt-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-[#64748B]">
          <div>
            © {new Date().getFullYear()} {brand.name}. Усі права захищено.
          </div>
          <div>
            Мережа смаку {brand.network.name} • м. {brand.address.city}
          </div>
        </div>
      </div>
    </footer>
  );
}
