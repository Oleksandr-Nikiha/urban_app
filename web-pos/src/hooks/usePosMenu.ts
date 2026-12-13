import { useEffect, useMemo, useState } from "react";
import { fetchMenu } from "../api/client";
import type { Category, Product } from "../types";

/** Меню закладу: завантаження при зміні закладу чи розблокуванні, категорія, пошук. */
export function usePosMenu(locationId: number, isLocked: boolean) {
  const [categories, setCategories] = useState<Category[]>([]);
  const [selectedCategoryId, setSelectedCategoryId] = useState<number | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [loadingMenu, setLoadingMenu] = useState(false);

  // Load menu on location change or unlock
  useEffect(() => {
    if (isLocked) return;
    setLoadingMenu(true);
    fetchMenu(locationId)
      .then((data) => {
        setCategories(data);
        setSelectedCategoryId(null);
      })
      .catch((err) => console.error("Error loading menu:", err))
      .finally(() => setLoadingMenu(false));
  }, [locationId, isLocked]);

  // Filtered products
  const displayedProducts = useMemo(() => {
    // Flatten products from categories
    const allProducts: Product[] = [];
    const seenIds = new Set<number>();

    for (const cat of categories) {
      if (selectedCategoryId === null || cat.id === selectedCategoryId || cat.parent_id === selectedCategoryId) {
        if (cat.products) {
          for (const p of cat.products) {
            if (!seenIds.has(p.id)) {
              seenIds.add(p.id);
              allProducts.push(p);
            }
          }
        }
      }
    }

    if (!searchQuery.trim()) return allProducts;

    const q = searchQuery.toLowerCase().trim();
    return allProducts.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        (p.description && p.description.toLowerCase().includes(q))
    );
  }, [categories, selectedCategoryId, searchQuery]);

  return {
    categories,
    selectedCategoryId,
    setSelectedCategoryId,
    searchQuery,
    setSearchQuery,
    loadingMenu,
    displayedProducts,
  };
}
