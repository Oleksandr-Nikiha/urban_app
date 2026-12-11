# web-shop — універсальний сайт закладу

Один код сайту для будь-якого закладу (піцерія, пекарня, кав'ярня).
Раніше це були дві майже однакові копії: `web-pizza` і `web-croissants`.
Тепер усе, що відрізняє заклади, лежить у `brands/<id>/`:

```
brands/
  pizza/
    brand.ts      ← назва, контакти, години, тексти, кольори, SEO
    public/       ← logo.svg, favicon.svg, manifest, robots.txt, sitemap.xml
  croissants/
    brand.ts
    public/
```

## Запуск

```bash
npm ci
BRAND=pizza npm run dev                 # або npm run dev:pizza
BRAND=croissants PORT=5174 npm run dev  # або npm run dev:croissants
BRAND=croissants npx vite build         # збірка одного бренду
npm run build:all                       # перевірка обох брендів
```

У Docker бренд задається build-аргументом `BRAND` (див. `docker-compose.yml`).

На публічному домені (хостовий Caddy) сайти віддаються статикою: `./scripts/deploy_frontend.sh cafe restaurants`
збирає бренди в `dist-croissants` / `dist-pizza` і розкладає в `/var/www/urban-bites/<cafe|restaurants>`.

## Як підключити новий заклад (~30 хв)

1. Скопіюйте `brands/pizza` у `brands/<новий-id>` (лише латиниця, цифри, дефіс).
2. Заповніть `brand.ts`: `locationId` (id закладу в таблиці `locations`),
   `orderSource`, `cartStorageKey`, `basePath`, контакти, години, тексти, кольори.
   TypeScript підкаже, якого поля бракує (`npx tsc --noEmit`).
3. Замініть лого та файли в `public/` (manifest, robots, sitemap — свої адреси).
4. Додайте сервіс у `docker-compose.yml` за зразком `web-pizza` (свій `BRAND`,
   `SITE_PREFIX`, профіль) і маршрут у `caddy/Caddyfile`.
5. Увімкніть профіль у `.env`: `COMPOSE_PROFILES=<новий-id>`.
6. Для публічного домену додайте застосунок у `scripts/deploy_frontend.sh` (контейнер, `--outDir dist-<id>`, каталог) і блок `handle_path` з `import urban_spa` у хостовий Caddyfile.

## Кольори

`brand.theme` перетворюється на CSS-змінні `--brand-*` (у `<head>` під час збірки),
а `src/index.css` робить з них Tailwind-кольори: `bg-accent`, `text-accent-light`,
`text-on-accent`, `bg-secondary`, `border-secondary-border/30` тощо.
Не пишіть фірмові hex-коди прямо в компонентах — лише ці токени.
Нейтральні сірі (#94A3B8, #181B22...) спільні для всіх брендів і лишаються як є.

## Що ще не винесено (наступні кроки)

- Шлях API `/urban-bites/api` і префікс `/urban-bites/` у посиланнях.
- Конфіг бренду поки у файлі й вшивається при збірці. Наступний крок —
  зберігати ці ж поля в БД (налаштування закладу) і віддавати через API,
  щоб власник міг міняти тексти й контакти в адмінці без перезбірки.
