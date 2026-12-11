import { useEffect, useState } from "react";
import { formatWebAddress, parseAddressString } from "../../utils/address.ts";
import {
  authTelegramWidget,
  fetchDeliveryAddresses,
  fetchWebOrder,
  fetchWebOrdersHistory,
  fetchWebProfile,
  updateWebProfile,
} from "../../api/client.ts";
import { useCart } from "../../context/CartContext.tsx";
import { useModalBehavior } from "../../hooks/useModalBehavior.ts";
import type { DeliveryAddress, ProductVariant } from "../../types/catalog.ts";
import type { OrderOut } from "../../types/order.ts";
import {
  clearSharedProfile,
  CUSTOMER_STORAGE_KEY,
  getSharedCookie,
  isUserAuthenticated,
  loadSavedProfile,
  ORDERS_HISTORY_STORAGE_KEY,
  saveSharedProfile,
  type SavedCustomer,
  type UserProfile,
} from "../../types/user.ts";
import { UserAvatar } from "../ui/UserAvatar.tsx";
import { LoyaltyBonusTab } from "./LoyaltyBonusTab.tsx";
import { OrdersHistoryTab } from "./OrdersHistoryTab.tsx";
import { PhoneAuthView } from "./PhoneAuthView.tsx";
import { ProfileSettingsTab } from "./ProfileSettingsTab.tsx";
import type { TelegramUser } from "./TelegramLoginWidget.tsx";
import { brand } from "../../brand/index.ts";

export interface UserCabinetModalProps {
  isOpen: boolean;
  onClose: () => void;
  onOpenTracking: (orderId: number) => void;
  onOpenCart: () => void;
  onProfileUpdated?: (profile: UserProfile) => void;
  isAuthenticated?: boolean;
  authReason?: "cabinet" | "checkout" | null;
  onAuthSuccess?: (profile: UserProfile) => void;
  /** Гість зберіг контакти у вікні входу перед оформленням — повернутися до чекауту. */
  onGuestCheckout?: () => void;
  brandTitle?: string;
  locationSubtitle?: string;
  cartEmoji?: string;
}

export function UserCabinetModal({
  isOpen,
  onClose,
  onOpenTracking,
  onOpenCart,
  onProfileUpdated,
  isAuthenticated = false,
  authReason = null,
  onAuthSuccess,
  onGuestCheckout,
  brandTitle,
  locationSubtitle = `м. ${brand.address.city}`,
  cartEmoji = "🛍️",
}: UserCabinetModalProps) {
  useModalBehavior({ isOpen, onClose });
  const { addItem } = useCart();
  const [currentView, setCurrentView] = useState<"profile" | "orders" | "auth" | "loyalty">("auth");
  const [profile, setProfile] = useState<UserProfile>({
    name: "",
    phone: "",
    street: "",
    house: "",
    apartment: "",
    bonuses: 0,
    isAuthenticated: false,
  });
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [loadingOrders, setLoadingOrders] = useState(false);
  const [streetsList, setStreetsList] = useState<DeliveryAddress[]>([]);

  // Синхронізація вкладки з авторизацією
  useEffect(() => {
    if (isOpen) {
      if (!isAuthenticated) {
        setCurrentView("auth");
      } else {
        setCurrentView("profile");
      }
    }
  }, [isOpen, isAuthenticated]);

  // Завантаження профілю з пам'яті при відкритті
  useEffect(() => {
    if (!isOpen) return;

    if (isAuthenticated) {
      fetchDeliveryAddresses(brand.deliveryCity)
        .then(setStreetsList)
        .catch(() => setStreetsList([]));
    }

    try {
      let savedProf = loadSavedProfile();
      let currentProfile: UserProfile = {
        name: "",
        phone: "",
        street: "",
        house: "",
        apartment: "",
        bonuses: 0,
        isAuthenticated: false,
      };

      if (!savedProf) {
        const cookiePhone = getSharedCookie("urban_auth_phone");
        const cookieTg = getSharedCookie("urban_auth_tg");
        if (cookiePhone || cookieTg) {
          savedProf = {
            name: "Клієнт",
            phone: cookiePhone || "",
            telegram_id: cookieTg ? Number(cookieTg) : null,
            street: "",
            house: "",
            apartment: "",
            bonuses: 0,
            auth_token: getSharedCookie("urban_auth_token"),
          };
        }
      }

      if (savedProf && isUserAuthenticated(savedProf)) {
        currentProfile = {
          ...currentProfile,
          ...savedProf,
          is_phone_verified: Boolean(savedProf.is_phone_verified),
          bonuses: savedProf.bonuses ?? 0,
          isAuthenticated: true,
        };
        setProfile(currentProfile);

        // Синхронізуємо актуальні дані з сервера (верифікація, збережені адреси, ПІБ, бонуси)
        if (currentProfile.telegram_id || currentProfile.phone) {
          void fetchWebProfile({
            telegram_id: currentProfile.telegram_id,
            phone: currentProfile.phone,
          }).then((serverUser) => {
            if (serverUser) {
              setProfile((prev) => {
                const parsedAddr = parseAddressString(serverUser.delivery_address);
                const merged: UserProfile = {
                  ...prev,
                  name: serverUser.full_name || prev.name,
                  first_name: serverUser.first_name || prev.first_name,
                  last_name: serverUser.last_name || prev.last_name,
                  phone: serverUser.phone || prev.phone,
                  telegram_id: serverUser.telegram_id || prev.telegram_id,
                  is_phone_verified: serverUser.is_phone_verified,
                  street: prev.street || serverUser.street || parsedAddr.street,
                  house: prev.house || serverUser.house || parsedAddr.house,
                  apartment: prev.apartment || serverUser.apartment || parsedAddr.apartment,
                  additional_address: prev.additional_address || serverUser.additional_address || "",
                  client_code: serverUser.client_code || prev.client_code,
                  bonuses: serverUser.bonus_balance ?? prev.bonuses ?? 0,
                  auth_token: serverUser.auth_token || prev.auth_token,
                };
                saveSharedProfile(merged);
                if (onProfileUpdated) onProfileUpdated(merged);
                return merged;
              });
            }
          });
        }

        if (isAuthenticated) {
          void loadOrders(currentProfile.phone, currentProfile.telegram_id, false);
        }
        return;
      }

      setProfile(currentProfile);
    } catch (err) {
      console.error("Помилка завантаження профілю", err);
    }
  }, [isOpen, isAuthenticated]);

  // Живе авто-оновлення замовлень кожні 4 секунди поки відкрите вікно для авторизованого користувача
  useEffect(() => {
    if (!isOpen || !isAuthenticated || (!profile.phone && !profile.telegram_id)) return;

    const timer = setInterval(() => {
      void loadOrders(profile.phone, profile.telegram_id, true);
    }, 4000);

    const handleOrderCreated = (e: Event) => {
      const customEvent = e as CustomEvent<OrderOut>;
      if (customEvent.detail) {
        setOrders((prev) => {
          const exists = prev.some((o) => o.id === customEvent.detail.id);
          return exists ? prev : [customEvent.detail, ...prev];
        });
      }
      void loadOrders(profile.phone, profile.telegram_id, true);
    };

    window.addEventListener("urban:order_created", handleOrderCreated);

    return () => {
      clearInterval(timer);
      window.removeEventListener("urban:order_created", handleOrderCreated);
    };
  }, [isOpen, isAuthenticated, profile.phone, profile.telegram_id]);

  // Після підтвердження номера в боті клієнт повертається на вкладку: підтягуємо
  // з сервера стан номера, телефон і бонуси (змінюються лише на сервері).
  useEffect(() => {
    if (!isOpen || !isAuthenticated) return;
    let lastRefresh = 0;
    const refresh = () => {
      if (document.visibilityState !== "visible" || Date.now() - lastRefresh < 2000) return;
      lastRefresh = Date.now();
      void fetchWebProfile({
        telegram_id: profile.telegram_id,
        phone: profile.phone,
      }).then((serverUser) => {
        if (!serverUser) return;
        setProfile((prev) => {
          const merged: UserProfile = {
            ...prev,
            phone: serverUser.phone || prev.phone,
            is_phone_verified: serverUser.is_phone_verified,
            bonuses: serverUser.bonus_balance ?? prev.bonuses ?? 0,
            client_code: serverUser.client_code || prev.client_code,
          };
          if (
            merged.phone === prev.phone &&
            merged.is_phone_verified === prev.is_phone_verified &&
            merged.bonuses === prev.bonuses
          ) {
            return prev;
          }
          saveSharedProfile(merged);
          if (onProfileUpdated) onProfileUpdated(merged);
          return merged;
        });
        // Номер щойно підтверджено — з'являються замовлення за ним
        if (serverUser.is_phone_verified && !profile.is_phone_verified) {
          void loadOrders(serverUser.phone || profile.phone, profile.telegram_id, true);
        }
      });
    };
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [isOpen, isAuthenticated, profile.telegram_id, profile.phone, profile.is_phone_verified]);

  const loadOrders = async (
    phone: string,
    telegramId?: number | null,
    silent: boolean = false,
  ) => {
    if (!isAuthenticated) return;
    if (!silent) setLoadingOrders(true);
    try {
      let fetchedOrders: OrderOut[] = [];

      // 1. Запит за номером телефону або telegram_id
      if (phone || telegramId) {
        fetchedOrders = await fetchWebOrdersHistory({
          phone: phone || undefined,
          telegramId: telegramId ? Number(telegramId) : undefined,
        });
      }

      // 2. Додатково перевіряємо локальну історію замовлень
      const savedHist = JSON.parse(
        localStorage.getItem(ORDERS_HISTORY_STORAGE_KEY) || "[]",
      );
      if (Array.isArray(savedHist) && savedHist.length > 0) {
        const existingIds = new Set(fetchedOrders.map((o) => o.id));
        const missingIds = savedHist.filter((id) => typeof id === "number" && !existingIds.has(id));

        if (missingIds.length > 0) {
          const additional = await Promise.allSettled(
            missingIds.slice(0, 5).map((id) => fetchWebOrder(id)),
          );
          for (const res of additional) {
            if (res.status === "fulfilled" && res.value) {
              fetchedOrders.push(res.value);
            }
          }
        }
      }

      // Сортування від найновіших до старіших
      fetchedOrders.sort((a, b) => b.id - a.id);
      setOrders(fetchedOrders);
    } catch (err) {
      if (!silent) console.error("Помилка завантаження замовлень", err);
    } finally {
      if (!silent) setLoadingOrders(false);
    }
  };

  const handleSaveProfile = async (updated: UserProfile) => {
    const toSave: UserProfile = {
      ...updated,
      is_phone_verified: Boolean(updated.is_phone_verified),
    };
    setProfile(toSave);
    saveSharedProfile(toSave);
    try {
      const cust: SavedCustomer = {
        name: toSave.name,
        phone: toSave.phone,
        street: toSave.street,
        house: toSave.house,
        apartment: toSave.apartment,
      };
      localStorage.setItem(CUSTOMER_STORAGE_KEY, JSON.stringify(cust));
    } catch {}

    if (onProfileUpdated) {
      onProfileUpdated(toSave);
    }

    if (toSave.telegram_id || toSave.phone) {
      const fullAddress = formatWebAddress(toSave.street, toSave.house, toSave.apartment);
      try {
        const userOut = await updateWebProfile({
          telegram_id: toSave.telegram_id || null,
          phone: toSave.phone || null,
          full_name: toSave.name || null,
          delivery_address: fullAddress || null,
          city: "Київ",
          street: toSave.street?.trim() || null,
          house: toSave.house?.trim() || null,
          apartment: toSave.apartment?.trim() || null,
          additional_address: toSave.additional_address || null,
          bonus_balance: toSave.bonuses,
        });
        if (userOut) {
          setProfile((prev) => {
            const synced: UserProfile = {
              ...prev,
              is_phone_verified: userOut.is_phone_verified,
              client_code: userOut.client_code || prev.client_code,
              bonuses: userOut.bonus_balance ?? prev.bonuses ?? 0,
              auth_token: userOut.auth_token || prev.auth_token,
            };
            saveSharedProfile(synced);
            if (onProfileUpdated) onProfileUpdated(synced);
            return synced;
          });
        }
      } catch (err) {
        console.warn("Помилка авто-синхронізації профілю на сервері:", err);
      }
    }

    if (toSave.phone || toSave.telegram_id) {
      void loadOrders(toSave.phone, toSave.telegram_id, true);
    }
  };

  const handleTelegramAuth = async (user: TelegramUser) => {
    try {
      const userOut = await authTelegramWidget(user);
      const updatedProfile: UserProfile = {
        ...profile,
        name: userOut.full_name || profile.name || user.first_name || "",
        phone: userOut.phone || profile.phone,
        telegram_id: userOut.telegram_id,
        username: user.username,
        avatar_url: user.photo_url || profile.avatar_url,
        bonuses: userOut.bonus_balance ?? 0,
        client_code: userOut.client_code || `UB-${userOut.telegram_id}`,
        is_phone_verified: userOut.is_phone_verified,
        isAuthenticated: true,
        auth_token: userOut.auth_token || profile.auth_token,
      };
      if ((userOut.street || userOut.delivery_address) && !profile.street) {
        const parsedAddr = parseAddressString(userOut.delivery_address);
        updatedProfile.street = userOut.street || parsedAddr.street;
        if (!profile.house) updatedProfile.house = userOut.house || parsedAddr.house;
        if (!profile.apartment) updatedProfile.apartment = userOut.apartment || parsedAddr.apartment;
      }
      setProfile(updatedProfile);
      saveSharedProfile(updatedProfile);
      if (onProfileUpdated) onProfileUpdated(updatedProfile);
      if (onAuthSuccess) {
        onAuthSuccess(updatedProfile);
      } else {
        setCurrentView("profile");
        void loadOrders(updatedProfile.phone, updatedProfile.telegram_id, false);
      }
    } catch (err) {
      console.error("Помилка авторизації Telegram віджета:", err);
    }
  };

  const handleDisconnectTelegram = () => {
    const updated: UserProfile = {
      ...profile,
      telegram_id: null,
      username: null,
      avatar_url: null,
      is_phone_verified: false,
    };
    handleSaveProfile(updated);
    void loadOrders(updated.phone, null, false);
  };

  const handleLogout = () => {
    clearSharedProfile();
    try {
      localStorage.removeItem(CUSTOMER_STORAGE_KEY);
    } catch {}
    const empty: UserProfile = {
      name: "",
      phone: "",
      street: "",
      house: "",
      apartment: "",
      bonuses: 0,
      is_phone_verified: false,
      isAuthenticated: false,
      telegram_id: null,
      username: null,
      avatar_url: null,
    };
    setProfile(empty);
    setOrders([]);
    setCurrentView("auth");
    if (onProfileUpdated) {
      onProfileUpdated(empty);
    }
  };

  const handleRepeatOrder = (order: OrderOut) => {
    const allItems = order.groups.flatMap((g) => g.items);

    for (const item of allItems) {
      const variant: ProductVariant = {
        id: item.variant_id ?? 0,
        label: item.variant_label,
        weight: null,
        price: item.unit_price,
      };

      const selectedOptions = (item.options || []).map((opt) => ({
        groupId: opt.id,
        groupName: opt.option_group_name,
        option: {
          variant_id: opt.id,
          name: opt.option_name,
          price_delta: opt.price_delta,
        },
      }));

      const extraPerUnit = selectedOptions.reduce((sum, o) => sum + o.option.price_delta, 0);

      addItem({
        productId: item.id,
        productName: item.product_name,
        imageUrl: null,
        variant,
        selectedOptions,
        qty: item.qty,
        extraPerUnit,
      });
    }

    onClose();
    onOpenCart();
  };

  if (!isOpen) return null;

  const ordersCount = orders.length;
  const activeOrdersCount = orders.filter(
    (o) =>
      o.status !== "completed" &&
      o.status !== "rejected" &&
      o.status !== "cancelled",
  ).length;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-xs p-0 sm:p-4 overflow-y-auto animate-in fade-in duration-200">
      <div className="fixed inset-0" onClick={onClose} />

      <div className="relative bg-[#14171E] rounded-t-3xl sm:rounded-3xl max-w-xl w-full max-h-[92vh] sm:max-h-[88vh] flex flex-col overflow-hidden shadow-2xl border border-white/10 z-10 animate-in slide-in-from-bottom-8 sm:zoom-in-95 duration-200 text-[#F1F5F9]">
        {/* Хедер модалки */}
        <div className="shrink-0 p-4 sm:p-5 border-b border-white/10 flex items-center justify-between bg-[#181B22] shadow-2xs">
          <div className="flex items-center gap-3">
            {isAuthenticated && currentView !== "profile" ? (
              <button
                type="button"
                onClick={() => setCurrentView("profile")}
                className="w-9 h-9 rounded-full bg-[#1E232B] hover:bg-[#282F3B] text-white border border-white/10 flex items-center justify-center font-bold text-sm cursor-pointer shadow-2xs active:scale-95 transition-all"
                title="Назад до профілю"
              >
                ←
              </button>
            ) : isAuthenticated ? (
              <UserAvatar
                avatarUrl={profile.avatar_url}
                name={profile.name || profile.username}
                size="md"
              />
            ) : (
              <div className="w-10 h-10 rounded-full bg-[#1E232B] border border-white/10 flex items-center justify-center text-lg shrink-0 text-white">
                {authReason === "checkout" ? cartEmoji : "🔐"}
              </div>
            )}
            <div>
              <h2 className="font-display text-lg sm:text-xl font-bold text-white">
                {!isAuthenticated
                  ? authReason === "checkout"
                    ? "Вхід для замовлення"
                    : "Вхід до кабінету"
                  : currentView === "orders"
                  ? "Мої замовлення"
                  : currentView === "loyalty"
                  ? "Бонусна програма"
                  : currentView === "auth"
                  ? "Авторизація"
                  : profile.name
                  ? `Вітаємо, ${profile.name.split(" ")[0]}!`
                  : "Особистий кабінет"}
              </h2>
              <div className="flex items-center gap-2 mt-0.5">
                <p className="text-xs text-[#94A3B8]">
                  {!isAuthenticated
                    ? authReason === "checkout"
                      ? "Авторизуйтесь, щоб оформити замовлення"
                      : "Авторизуйтесь для перегляду профілю"
                    : profile.phone ? profile.phone : `Профіль клієнта ${brand.network.name}`}
                </p>
                {isAuthenticated && profile.telegram_id && (
                  <span className="text-[10px] bg-blue-950/60 text-blue-300 border border-blue-500/30 font-semibold px-2 py-0.2 rounded-full">
                    Telegram ✓
                  </span>
                )}
                {isAuthenticated && profile.is_phone_verified && (
                  <span className="text-[10px] bg-emerald-950/60 text-emerald-300 border border-emerald-500/30 font-semibold px-2 py-0.2 rounded-full">
                    Верифіковано ✓
                  </span>
                )}
              </div>
            </div>
          </div>

          <button
            onClick={onClose}
            type="button"
            aria-label="Закрити"
            className="w-9 h-9 rounded-full bg-[#1E232B] hover:bg-[#282F3B] text-white border border-white/10 flex items-center justify-center font-bold text-sm cursor-pointer shadow-xs active:scale-95 transition-all"
          >
            ✕
          </button>
        </div>

        {/* Тіло модального вікна */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-4 overscroll-contain">
          {!isAuthenticated || currentView === "auth" ? (
            <PhoneAuthView
              authReason={authReason}
              brandName={brandTitle}
              cartEmoji={cartEmoji}
              onTelegramAuth={handleTelegramAuth}
              onGuestContinue={authReason === "checkout" ? onGuestCheckout : undefined}
              onCancel={isAuthenticated ? () => setCurrentView("profile") : undefined}
            />
          ) : currentView === "orders" ? (
            <OrdersHistoryTab
              orders={orders}
              loading={loadingOrders}
              onRepeatOrder={handleRepeatOrder}
              onOpenTracking={(id) => {
                onClose();
                onOpenTracking(id);
              }}
              onRefresh={() => void loadOrders(profile.phone, profile.telegram_id, false)}
            />
          ) : currentView === "loyalty" ? (
            <LoyaltyBonusTab
              bonuses={profile.bonuses ?? 0}
              phone={profile.phone}
              clientCode={profile.client_code}
              telegramId={profile.telegram_id}
            />
          ) : (
            <ProfileSettingsTab
              profile={profile}
              ordersCount={ordersCount}
              activeOrdersCount={activeOrdersCount}
              streetsList={streetsList}
              onOpenOrders={() => setCurrentView("orders")}
              onOpenLoyalty={() => setCurrentView("loyalty")}
              onSaveProfile={handleSaveProfile}
              onLogout={handleLogout}
              onTelegramAuth={handleTelegramAuth}
              onDisconnectTelegram={handleDisconnectTelegram}
            />
          )}
        </div>

        {/* Футер */}
        <div className="shrink-0 p-3 sm:p-4 border-t border-white/10 bg-[#181B22] flex items-center justify-between">
          <div className="text-[11px] text-[#94A3B8]">
            {currentView === "orders" ? (
              <span className="flex items-center gap-1.5 font-semibold text-emerald-400">
                <span className="relative flex h-2 w-2">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
                </span>
                Авто-оновлення статусів активне
              </span>
            ) : currentView === "loyalty" ? (
              <span>1 бонус = 1 ₴ знижки на замовлення</span>
            ) : (
              <span>{locationSubtitle}</span>
            )}
          </div>

          <button
            onClick={onClose}
            type="button"
            className="bg-[#222732] hover:bg-[#2A313E] text-white border border-white/10 py-2 px-6 rounded-xl font-bold text-xs sm:text-sm shadow-xs transition-transform active:scale-95 cursor-pointer"
          >
            Закрити
          </button>
        </div>
      </div>
    </div>
  );
}
