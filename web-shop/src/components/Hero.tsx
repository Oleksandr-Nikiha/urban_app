import { brand, fullAddress } from "../brand/index.ts";

interface HeroProps {
  onScrollToMenu: () => void;
}

const FLOATING_TONE = {
  secondary: {
    icon: "bg-secondary text-secondary-text border border-secondary-border/30 shadow-xs",
    title: "text-secondary-text-strong",
  },
  accent: {
    icon: "bg-accent/15 text-accent-light border border-accent/30 shadow-xs",
    title: "text-accent-light",
  },
  neutral: {
    icon: "bg-[#252A34]",
    title: "text-[#F1F5F9]",
  },
} as const;

export function Hero({ onScrollToMenu }: HeroProps) {
  const { texts, images } = brand;
  const floating = texts.heroFloatingCard;
  const floatingTone = FLOATING_TONE[floating.tone];

  return (
    <section id="hero" className="relative overflow-hidden bg-gradient-to-b from-transparent via-[#14171E]/60 to-[#121417]/80 pt-8 pb-16 md:py-20 border-b border-white/10">
      <div className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-8 items-center">
          {/* Текстовий блок */}
          <div className="lg:col-span-7 space-y-6 text-center lg:text-left">
            <div className="inline-flex items-center gap-2 bg-accent/15 text-accent-light border border-accent/30 px-3.5 py-1.5 rounded-full text-xs sm:text-sm font-semibold tracking-wide">
              <span>{texts.badgeEmoji}</span>
              <span>{texts.heroBadge}</span>
            </div>

            <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl font-extrabold text-white leading-[1.12]">
              {texts.heroTitleLines.map((line, i) => (
                <span key={line}>
                  {i > 0 && <br className="hidden sm:inline" />}
                  {i > 0 ? " " : ""}
                  {line}
                </span>
              ))}
            </h1>

            <p className="text-base sm:text-lg text-[#94A3B8] max-w-xl mx-auto lg:mx-0 leading-relaxed">
              {texts.heroDescription} Швидка доставка по місту від {brand.freeDeliveryFrom}&nbsp;₴
              безкоштовно або самовивіз: {fullAddress}.
            </p>

            <div className="flex flex-wrap items-center justify-center lg:justify-start gap-4 pt-2">
              <button
                onClick={onScrollToMenu}
                type="button"
                className="bg-accent hover:bg-accent-dark text-on-accent px-7 py-3.5 rounded-2xl font-bold text-base shadow-lg shadow-accent/30 hover:shadow-xl transition-all active:scale-95 cursor-pointer"
              >
                {brand.emoji} Переглянути меню
              </button>
              <a
                href={`tel:${brand.phone.tel}`}
                className="bg-[#1A1D24] hover:bg-[#242933] text-[#F1F5F9] border border-white/15 px-6 py-3.5 rounded-2xl font-bold text-base shadow-sm transition-all flex items-center gap-2"
              >
                <span>📞</span>
                <span>{brand.phone.display}</span>
              </a>
            </div>

            {/* Переваги */}
            <div className="grid grid-cols-3 gap-3 pt-6 border-t border-white/10 max-w-lg mx-auto lg:mx-0 text-left">
              {texts.heroFeatures.map((feature) => (
                <div key={feature.title} className="space-y-1">
                  <div className="text-xl">{feature.emoji}</div>
                  <div className="text-xs sm:text-sm font-bold text-white">{feature.title}</div>
                  <div className="text-[11px] text-[#94A3B8]">{feature.subtitle}</div>
                </div>
              ))}
            </div>
          </div>

          {/* Фото-композиція */}
          <div className="lg:col-span-5 relative">
            <div className="relative mx-auto max-w-md lg:max-w-none">
              <div className="aspect-[4/3] sm:aspect-square rounded-3xl overflow-hidden shadow-2xl border-4 border-white/10 relative z-10 bg-[#1A1D24]">
                <img
                  src={images.hero}
                  alt={images.heroAlt}
                  className="w-full h-full object-cover transform hover:scale-105 transition-transform duration-700 opacity-90"
                />
              </div>

              {/* Декоративні плашки */}
              <div className="absolute -bottom-5 -left-5 bg-[#181B22]/95 backdrop-blur-md rounded-2xl p-4 shadow-2xl border border-white/10 z-20 flex items-center gap-3">
                <div className={`w-10 h-10 rounded-xl flex items-center justify-center text-xl ${floatingTone.icon}`}>
                  {floating.emoji}
                </div>
                <div>
                  <div className={`text-xs font-bold ${floatingTone.title}`}>{floating.title}</div>
                  <div className="text-[11px] text-[#94A3B8]">{floating.subtitle}</div>
                </div>
              </div>

              <div className="absolute -top-4 -right-4 bg-[#1E232B] text-white border border-white/10 rounded-2xl p-3.5 shadow-2xl z-20 hidden sm:flex items-center gap-2 text-xs font-semibold">
                <span>⭐</span>
                <span>{texts.heroCornerBadge}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
