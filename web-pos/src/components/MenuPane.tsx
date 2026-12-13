import type { Category, Product } from "../types";
import { CategoryTabs } from "./CategoryTabs";
import { MobileCartBar } from "./MobileCartBar";
import { ProductGrid } from "./ProductGrid";

interface MenuPaneProps {
  /** На телефоні меню ховається, поки відкритий чек. */
  mobileTab: "menu" | "cart";
  categories: Category[];
  selectedCategoryId: number | null;
  onSelectCategory: (catId: number | null) => void;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  loadingMenu: boolean;
  products: Product[];
  onSelectProduct: (product: Product) => void;
  cartTotalCount: number;
  cartTotalSum: number;
  appendingOrderId: number | null;
  onOpenCart: () => void;
}

/** Ліва частина терміналу: категорії, пошук, сітка страв і (на телефоні) смужка чека. */
export function MenuPane({
  mobileTab,
  categories,
  selectedCategoryId,
  onSelectCategory,
  searchQuery,
  onSearchChange,
  loadingMenu,
  products,
  onSelectProduct,
  cartTotalCount,
  cartTotalSum,
  appendingOrderId,
  onOpenCart,
}: MenuPaneProps) {
  return (
    <main
      className={`flex-1 flex-col p-3 sm:p-5 overflow-hidden ${
        mobileTab === "cart" ? "hidden lg:flex" : "flex"
      }`}
    >
      <CategoryTabs
        categories={categories}
        selectedCategoryId={selectedCategoryId}
        onSelectCategory={onSelectCategory}
        searchQuery={searchQuery}
        onSearchChange={onSearchChange}
      />

      {loadingMenu ? (
        <div className="flex-1 flex items-center justify-center text-zinc-400">
          <div className="w-8 h-8 rounded-full border-2 border-amber-500 border-t-transparent animate-spin mr-3" />
          <span>Завантаження меню...</span>
        </div>
      ) : (
        <ProductGrid
          products={products}
          onSelectProduct={onSelectProduct}
        />
      )}

      {/* Mobile sticky bottom cart bar */}
      <MobileCartBar
        cartTotalCount={cartTotalCount}
        cartTotalSum={cartTotalSum}
        appendingOrderId={appendingOrderId}
        onOpenCart={onOpenCart}
      />
    </main>
  );
}
