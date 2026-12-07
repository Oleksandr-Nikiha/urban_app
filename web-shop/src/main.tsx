import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App.tsx";
import { CartProvider } from "./context/CartContext.tsx";
import "./index.css";
import { brand } from "./brand/index.ts";

const rootElement = document.getElementById("root");
if (!rootElement) {
  throw new Error("Не знайдено елемент #root");
}

createRoot(rootElement).render(
  <StrictMode>
    <CartProvider storageKey={brand.cartStorageKey}>
      <App />
    </CartProvider>
  </StrictMode>,
);

