import { brand } from "../../brand/index.ts";

export function AboutSection() {
  return (
    <section
      id="about"
      className="bg-transparent py-16 sm:py-20 border-t border-white/10"
      style={{
        scrollMarginTop:
          "calc(var(--header-height, 96px) + var(--category-nav-height, 56px) + 16px)",
      }}
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          <div className="lg:col-span-7 space-y-6">
            <div className="inline-flex items-center gap-2 bg-accent/15 text-accent-light border border-accent/30 px-3.5 py-1.5 rounded-full text-xs font-bold uppercase tracking-wider">
              <span>{brand.texts.badgeEmoji}</span>
              <span>{brand.texts.aboutBadge}</span>
            </div>
            <h2 className="font-display text-3xl sm:text-4xl lg:text-5xl font-bold text-white leading-tight">
              {brand.texts.aboutTitle}
            </h2>
            <div className="space-y-4 text-[#94A3B8] leading-relaxed text-sm sm:text-base">
              {brand.texts.aboutParagraphs.map((paragraph, i) => (
                <p key={i}>
                  {i === 0 && <strong className="text-white">{brand.name}</strong>} {paragraph}
                </p>
              ))}
            </div>

            {/* Ключові факти */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pt-4 border-t border-white/10">
              {brand.texts.aboutFacts.map((fact) => (
                <div key={fact.subtitle}>
                  <div className="font-display text-2xl sm:text-3xl font-extrabold text-accent-light">
                    {fact.title}
                  </div>
                  <div className="text-xs text-[#94A3B8] mt-0.5">{fact.subtitle}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-5 grid grid-cols-2 gap-4">
            {brand.images.about.map((image, i) => (
              <div
                key={image.src}
                className={`aspect-[4/5] rounded-3xl overflow-hidden shadow-2xl bg-[#1A1D24] border border-white/10 ${i % 2 === 1 ? "mt-8" : ""}`}
              >
                <img
                  src={image.src}
                  alt={image.alt}
                  className="w-full h-full object-cover hover:scale-105 transition-transform duration-500 opacity-90 hover:opacity-100"
                />
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
