import { useEffect, useState } from "react";
import { DEFAULT_PRODUCT_IMAGE, fetchProductDetail, getImageUrl } from "../api/client.ts";
import { useCart } from "../context/CartContext.tsx";
import { useModalBehavior } from "../hooks/useModalBehavior.ts";
import type { SelectedOptionWithGroup } from "../types/cart.ts";
import type { ProductDetail, ProductOptionItem, ProductVariant } from "../types/catalog.ts";

interface ProductModalProps {
  productId: number;
  onClose: () => void;
}

export function ProductModal({ productId, onClose }: ProductModalProps) {
  useModalBehavior({ isOpen: true, onClose });

  const { addItem } = useCart();
  const [product, setProduct] = useState<ProductDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedVariant, setSelectedVariant] = useState<ProductVariant | null>(null);
  const [selectedOptions, setSelectedOptions] = useState<SelectedOptionWithGroup[]>([]);
  const [qty, setQty] = useState(1);

  useEffect(() => {
    let isMounted = true;
    setLoading(true);
    fetchProductDetail(productId)
      .then((data) => {
        if (!isMounted) return;
        setProduct(data);
        if (data.variants.length > 0) {
          setSelectedVariant(data.variants[0]);
        }
      })
      .catch((err) => {
        if (!isMounted) return;
        setError(err.message || "Помилка завантаження страви");
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [productId]);

  if (loading) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
        <div className="bg-[#181B22] rounded-3xl p-8 max-w-sm w-full text-center space-y-4 border border-white/10 shadow-2xl">
          <div className="w-12 h-12 border-4 border-accent border-t-transparent rounded-full animate-spin mx-auto"></div>
          <p className="text-sm font-bold text-[#CBD5E1]">Завантажуємо смаколики...</p>
        </div>
      </div>
    );
  }

  if (error || !product || !selectedVariant) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
        <div className="bg-[#181B22] rounded-3xl p-8 max-w-sm w-full text-center space-y-4 border border-white/10 shadow-2xl">
          <p className="text-red-400 font-bold">{error || "Страву не знайдено"}</p>
          <button
            onClick={onClose}
            type="button"
            className="w-full bg-[#222731] hover:bg-[#2C3340] text-white py-2.5 rounded-xl font-bold cursor-pointer border border-white/10"
          >
            Закрити
          </button>
        </div>
      </div>
    );
  }

  // Розрахунок опцій з урахуванням безкоштовної квоти (free_count)
  let extraOptionsCostPerUnit = 0;
  product.option_groups.forEach((group) => {
    const chosenInGroup = selectedOptions.filter((o) => o.groupId === group.group_id);
    const deltas: number[] = [];
    chosenInGroup.forEach((o) => {
      const count = o.qty || 1;
      for (let i = 0; i < count; i++) {
        deltas.push(o.option.price_delta);
      }
    });
    deltas.sort((a, b) => b - a);
    const charged = deltas.slice(group.free_count);
    const sum = charged.reduce((acc, d) => acc + d, 0);
    extraOptionsCostPerUnit += sum;
  });

  const unitTotal = selectedVariant.price + extraOptionsCostPerUnit;
  const totalPrice = unitTotal * qty;

  const handleToggleSingleOption = (
    groupId: number,
    groupName: string,
    option: ProductOptionItem,
  ) => {
    setSelectedOptions((prev) => {
      const alreadyIndex = prev.findIndex(
        (o) => o.groupId === groupId && o.option.variant_id === option.variant_id,
      );

      const otherGroups = prev.filter((o) => o.groupId !== groupId);
      if (alreadyIndex > -1) {
        // Якщо вже вибрано — знімаємо (радіо/одиничний вибір)
        return otherGroups;
      }
      return [...otherGroups, { groupId, groupName, option, qty: 1 }];
    });
  };

  const handleChangeOptionCount = (
    groupId: number,
    groupName: string,
    option: ProductOptionItem,
    delta: number,
    maxSelect: number,
  ) => {
    setSelectedOptions((prev) => {
      const inGroup = prev.filter((o) => o.groupId === groupId);
      const totalUnitsInGroup = inGroup.reduce((sum, o) => sum + (o.qty || 1), 0);
      const existing = prev.find(
        (o) => o.groupId === groupId && o.option.variant_id === option.variant_id,
      );
      const currentCount = existing ? (existing.qty || 1) : 0;
      const newCount = currentCount + delta;

      if (delta > 0 && totalUnitsInGroup >= maxSelect) {
        return prev;
      }

      if (newCount <= 0) {
        return prev.filter(
          (o) => !(o.groupId === groupId && o.option.variant_id === option.variant_id),
        );
      }

      if (existing) {
        return prev.map((o) =>
          o.groupId === groupId && o.option.variant_id === option.variant_id
            ? { ...o, qty: newCount }
            : o,
        );
      }

      return [...prev, { groupId, groupName, option, qty: newCount }];
    });
  };

  const handleAddToCart = () => {
    addItem({
      productId: product.id,
      productName: product.name,
      imageUrl: product.image_url,
      variant: selectedVariant,
      selectedOptions,
      qty,
      extraPerUnit: extraOptionsCostPerUnit,
    });
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-xs p-0 sm:p-4 overflow-y-auto animate-in fade-in duration-200">
      <div className="relative bg-[#14171E] rounded-t-3xl sm:rounded-3xl max-w-xl w-full max-h-[92vh] sm:max-h-[90vh] flex flex-col overflow-hidden shadow-2xl border border-white/10 animate-in slide-in-from-bottom-8 sm:zoom-in-95 duration-200 text-[#F1F5F9]">
        {/* Кнопка закриття */}
        <button
          onClick={onClose}
          type="button"
          aria-label="Закрити"
          className="absolute top-3 right-3 sm:top-4 sm:right-4 z-20 w-9 h-9 sm:w-10 sm:h-10 rounded-full bg-[#1E232B]/90 backdrop-blur-md text-white hover:bg-[#282F3B] flex items-center justify-center font-bold text-lg sm:text-xl shadow-md cursor-pointer transition-transform hover:scale-110 active:scale-95 border border-white/10"
        >
          ✕
        </button>

        {/* Скролабельний вміст модального вікна */}
        <div className="flex-1 overflow-y-auto overscroll-contain">
          {/* Зображення страви */}
          <div className="relative w-full h-56 sm:h-72 bg-[#121419] overflow-hidden flex items-center justify-center border-b border-white/10">
            <img
              src={getImageUrl(product.image_url)}
              alt={product.name}
              onError={(e) => {
                (e.currentTarget as HTMLImageElement).src = DEFAULT_PRODUCT_IMAGE;
              }}
              className="w-full h-full object-cover sm:object-contain transition-all duration-300 opacity-95"
            />
          </div>

          {/* Тіло з опціями */}
          <div className="p-5 sm:p-7 space-y-6">
            <div>
              <h2 className="font-display text-2xl sm:text-3xl font-bold text-white">
                {product.name}
              </h2>
            {product.description && (
              <p className="mt-2 text-sm sm:text-base text-[#94A3B8] leading-relaxed">
                {product.description}
              </p>
            )}
          </div>

          {/* Вибір варіанту / розміру */}
          {product.variants.length > 1 && (
            <div className="space-y-3">
              <label className="block text-xs font-bold uppercase tracking-wider text-[#94A3B8]">
                Оберіть розмір / варіант
              </label>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                {product.variants.map((v) => {
                  const isSelected = selectedVariant.id === v.id;
                  return (
                    <button
                      key={v.id}
                      onClick={() => setSelectedVariant(v)}
                      type="button"
                      className={`p-3 rounded-2xl border text-left transition-all cursor-pointer ${
                        isSelected
                          ? "border-accent-light bg-accent/15 shadow-sm ring-2 ring-accent-light/20"
                          : "border-white/10 hover:border-white/25 bg-[#181B22]"
                      }`}
                    >
                      <div className="font-bold text-sm text-white">{v.label}</div>
                      <div className="flex items-center justify-between text-xs text-[#94A3B8] mt-1">
                        {v.weight && <span>{v.weight} г</span>}
                        <span className="font-extrabold text-accent-light">{v.price} ₴</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Групи опцій / додатків */}
          {product.option_groups.map((group) => {
            const isMulti = group.max_select > 1;
            const inGroup = selectedOptions.filter((o) => o.groupId === group.group_id);
            const totalUnits = inGroup.reduce((sum, o) => sum + (o.qty || 1), 0);

            return (
              <div key={group.group_id} className="space-y-3 pt-3 border-t border-white/10">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-bold text-white">{group.name}</span>
                    {group.free_count > 0 && (
                      <span className="text-xs text-emerald-300 bg-emerald-950/60 px-2 py-0.5 rounded-full font-semibold border border-emerald-500/30">
                        {group.free_count} безкоштовно
                      </span>
                    )}
                  </div>
                  <span className="text-xs text-[#94A3B8]">
                    {isMulti
                      ? `обрано ${totalUnits} з ${group.max_select}`
                      : "Оберіть 1"}
                  </span>
                </div>

                <div className="space-y-2">
                  {group.items.map((opt) => {
                    const existing = selectedOptions.find(
                      (o) =>
                        o.groupId === group.group_id && o.option.variant_id === opt.variant_id,
                    );
                    const count = existing ? (existing.qty || 1) : 0;
                    const isChecked = count > 0;

                    if (isMulti) {
                      return (
                        <div
                          key={opt.variant_id}
                          className={`flex items-center justify-between p-3 rounded-2xl border text-sm transition-all ${
                            isChecked
                              ? "border-accent-light bg-accent/15"
                              : "border-white/10 bg-[#181B22] hover:border-white/20"
                          }`}
                        >
                          <div className="flex-1 pr-3">
                            <span className="font-bold text-white">{opt.name}</span>
                            {opt.price_delta > 0 && (
                              <span className="text-xs text-[#94A3B8] ml-2 font-medium">
                                +{opt.price_delta} ₴
                              </span>
                            )}
                          </div>

                          <div className="flex items-center gap-2 bg-[#121417] rounded-xl border border-white/10 p-1 shrink-0">
                            <button
                              type="button"
                              onClick={() =>
                                handleChangeOptionCount(
                                  group.group_id,
                                  group.name,
                                  opt,
                                  -1,
                                  group.max_select,
                                )
                              }
                              disabled={count === 0}
                              className="w-7 h-7 rounded-lg bg-[#1E232B] text-white font-bold disabled:opacity-30 hover:bg-[#282F3B] flex items-center justify-center cursor-pointer shadow-2xs active:scale-95"
                            >
                              −
                            </button>
                            <span className="w-5 text-center font-extrabold text-xs text-white">
                              {count}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                handleChangeOptionCount(
                                  group.group_id,
                                  group.name,
                                  opt,
                                  1,
                                  group.max_select,
                                )
                              }
                              disabled={totalUnits >= group.max_select}
                              className="w-7 h-7 rounded-lg bg-[#1E232B] text-white font-bold disabled:opacity-30 hover:bg-[#282F3B] flex items-center justify-center cursor-pointer shadow-2xs active:scale-95"
                            >
                              +
                            </button>
                          </div>
                        </div>
                      );
                    }

                    return (
                      <button
                        key={opt.variant_id}
                        onClick={() =>
                          handleToggleSingleOption(group.group_id, group.name, opt)
                        }
                        type="button"
                        className={`w-full flex items-center justify-between p-3 rounded-2xl border text-sm transition-all cursor-pointer ${
                          isChecked
                            ? "border-accent-light bg-accent/15 font-bold text-white"
                            : "border-white/10 hover:border-white/25 text-[#CBD5E1] bg-[#181B22]"
                        }`}
                      >
                        <div className="flex items-center gap-2.5">
                          <span
                            className={`w-4 h-4 rounded-full flex items-center justify-center border text-[10px] ${
                              isChecked
                                ? "bg-accent border-accent text-on-accent"
                                : "border-white/20"
                            }`}
                          >
                            {isChecked ? "✓" : ""}
                          </span>
                          <span>{opt.name}</span>
                        </div>
                        {opt.price_delta > 0 && (
                          <span className="text-xs text-[#94A3B8]">+{opt.price_delta} ₴</span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
          </div>
        </div>

        {/* Зафіксований футер із кількістю та кнопкою додавання */}
        <div className="shrink-0 p-4 sm:p-5 border-t border-white/10 bg-[#181B22] flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 bg-[#121417] rounded-2xl border border-white/10 p-1 shrink-0">
            <button
              onClick={() => setQty((q) => Math.max(1, q - 1))}
              type="button"
              className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl bg-[#1E232B] text-white font-bold hover:bg-[#282F3B] shadow-xs flex items-center justify-center cursor-pointer active:scale-95 text-base sm:text-lg"
            >
              −
            </button>
            <span className="w-6 sm:w-8 text-center font-extrabold text-sm sm:text-base text-white">
              {qty}
            </span>
            <button
              onClick={() => setQty((q) => q + 1)}
              type="button"
              className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl bg-[#1E232B] text-white font-bold hover:bg-[#282F3B] shadow-xs flex items-center justify-center cursor-pointer active:scale-95 text-base sm:text-lg"
            >
              +
            </button>
          </div>

          <button
            onClick={handleAddToCart}
            type="button"
            className="flex-1 bg-accent hover:bg-accent-dark text-on-accent py-3 sm:py-3.5 px-4 sm:px-6 rounded-2xl font-bold text-sm sm:text-base shadow-lg shadow-accent/25 transition-all active:scale-98 cursor-pointer flex items-center justify-between"
          >
            <span>В кошик</span>
            <span className="bg-white/20 text-white px-2.5 py-0.5 rounded-lg text-sm sm:text-base font-extrabold">{totalPrice} ₴</span>
          </button>
        </div>
      </div>
    </div>
  );
}

