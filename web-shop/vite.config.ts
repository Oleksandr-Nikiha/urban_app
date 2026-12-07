import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin, type UserConfig } from "vite";
import { existsSync } from "node:fs";
import { fileURLToPath, URL } from "node:url";
import type { BrandConfig } from "./src/brand/types.ts";
import { renderBrandHead, renderThemeVars } from "./src/brand/html.ts";

/**
 * Один код сайту — різні заклади.
 * Бренд обирається змінною BRAND (pizza, croissants, ...), за замовчуванням pizza.
 * Конфіг: brands/<BRAND>/brand.ts, статика (лого, manifest, robots): brands/<BRAND>/public.
 */
async function loadBrand(id: string): Promise<{ brand: BrandConfig; dir: string }> {
  if (!/^[a-z0-9-]+$/.test(id)) throw new Error(`Некоректна назва бренду: ${id}`);
  const dir = fileURLToPath(new URL(`./brands/${id}/`, import.meta.url));
  const file = `${dir}brand.ts`;
  if (!existsSync(file)) throw new Error(`Бренд "${id}" не знайдено: немає ${file}`);
  const mod = await import(/* @vite-ignore */ file);
  return { brand: mod.default as BrandConfig, dir };
}

function brandPlugin(brand: BrandConfig, brandFile: string): Plugin {
  const VIRTUAL_ID = "virtual:brand";
  return {
    name: "urban-brand",
    resolveId(id) {
      if (id === VIRTUAL_ID) return brandFile;
      return null;
    },
    transformIndexHtml(html) {
      return html
        .replace("<!--brand-head-->", renderBrandHead(brand))
        .replace("<!--brand-theme-->", renderThemeVars(brand.theme));
    },
  };
}

export default defineConfig(async ({ mode }): Promise<UserConfig> => {
  const env = loadEnv(mode, process.cwd(), "");
  const apiTarget = env.VITE_API_TARGET || "http://api:8000";
  const brandId = env.BRAND || "pizza";
  const { brand, dir } = await loadBrand(brandId);

  return {
    base: brand.basePath,
    publicDir: `${dir}public`,
    plugins: [react(), tailwindcss(), brandPlugin(brand, `${dir}brand.ts`)],

    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
      },
    },

    server: {
      host: "0.0.0.0",
      port: Number(env.PORT) || 5175,
      strictPort: true,
      allowedHosts: true,
      proxy: {
        "/api": {
          target: apiTarget,
          changeOrigin: true,
        },
      },
    },
  };
});
