import { useEffect, useState } from "react";
import { formatWebAddress } from "../utils/address.ts";
import { fetchCaptchaConfig, submitWebOrder } from "../api/client.ts";
import { useCart } from "../context/CartContext.tsx";
import { useModalBehavior } from "../hooks/useModalBehavior.ts";
import {
  type CaptchaConfig,
  type OrderOut,
  type WebOrderCreatePayload,
} from "../types/order.ts";
import {
  CUSTOMER_STORAGE_KEY,
  isUserAuthenticated,
  type SavedCustomer,
  type UserProfile,
} from "../types/user.ts";
import {
  handlePhoneKeyDown,
  isValidUkrainianPhone,
  normalizeE164Phone,
} from "../utils/phone.ts";
import { getWorkingHoursInfo } from "../utils/workingHours.ts";
import { AddressFields } from "./checkout/AddressFields.tsx";
import { BonusToggle } from "./checkout/BonusToggle.tsx";
import { CheckoutBanners } from "./checkout/CheckoutBanners.tsx";
import { CheckoutFooter } from "./checkout/CheckoutFooter.tsx";
import { CustomerInfoFields } from "./checkout/CustomerInfoFields.tsx";
import { FulfillmentToggle } from "./checkout/FulfillmentToggle.tsx";
import {
  buildOrderItems,
  readStoredTelegramId,
  recordOrderLocally,
  rememberCustomer,
} from "./checkout/orderLocal.ts";
import { TurnstileWidget } from "./checkout/TurnstileWidget.tsx";
import { useCheckoutForm } from "./checkout/useCheckoutForm.ts";
import { brand, deliveryHours, fullAddress } from "../brand/index.ts";

export { CUSTOMER_STORAGE_KEY, type SavedCustomer };

export interface CheckoutModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: (order: OrderOut, updatedProfile?: UserProfile) => void;
  isAuthenticated?: boolean;
  userProfile?: UserProfile | null;
  onRequireAuth?: () => void;
  onAuthSuccess?: (profile: UserProfile) => void;
  locationId?: number;
  source?: string;
  brandTitle?: string;
  brandLocationSubtitle?: string;
  pickupAddress?: string;
  pickupWorkingHours?: string;
  deliveryWorkingHours?: string;
  examplePhone?: string;
}

export function CheckoutModal({
  isOpen,
  onClose,
  onSuccess,
  isAuthenticated = false,
  userProfile,
  onRequireAuth,
  onAuthSuccess,
  locationId,
  source,
  brandTitle,
  brandLocationSubtitle,
  pickupAddress,
  pickupWorkingHours,
  deliveryWorkingHours,
  examplePhone,
}: CheckoutModalProps) {
  useModalBehavior({ isOpen, onClose });

  const { items, totalPrice, clearCart } = useCart();

  const form = useCheckoutForm({ isOpen, isAuthenticated, userProfile });
  const {
    fulfillmentType,
    street,
    house,
    apartment,
    name,
    phone,
    paymentMethod,
    scheduledTime,
    isAsap,
    comment,
    saveDetails,
  } = form;

  const [useBonuses, setUseBonuses] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Капча Turnstile для замовлення без входу (вмикається на сервері)
  const [captchaConfig, setCaptchaConfig] = useState<CaptchaConfig | null>(null);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [captchaReset, setCaptchaReset] = useState(0);
  const captchaRequired = !isAuthenticated && Boolean(captchaConfig?.site_key);

  useEffect(() => {
    if (!isOpen || isAuthenticated) return;
    let cancelled = false;
    void fetchCaptchaConfig().then((cfg) => {
      if (!cancelled) setCaptchaConfig(cfg);
    });
    return () => {
      cancelled = true;
    };
  }, [isOpen, isAuthenticated]);

  const resolvedLocationId = locationId ?? brand.locationId;
  const resolvedSource = source ?? brand.orderSource;
  const resolvedBrandTitle = brandTitle ?? brand.name;
  const resolvedBrandLocationSubtitle = brandLocationSubtitle ?? fullAddress;
  const resolvedPickupAddress = pickupAddress ?? `${fullAddress} (${brand.name})`;
  const resolvedPickupWorkingHours =
    pickupWorkingHours ??
    `${brand.venueNoun.openPhrase} з ${brand.hours.opens} до ${brand.hours.closes}. ${brand.texts.pickupNote}`;
  const resolvedDeliveryWorkingHours = deliveryWorkingHours ?? `🛵 Доставка щодня: ${deliveryHours}`;
  const resolvedExamplePhone = examplePhone ?? brand.texts.phoneExample;

  const hoursInfo = getWorkingHoursInfo();

  const userBonusBalance = userProfile?.bonuses ?? 0;
  // Дозволяємо сплатити бонусами до 30% вартості замовлення або до суми балансу (щонайменше 1 грн до сплати)
  const maxBonusDiscount = Math.min(
    userBonusBalance,
    Math.min(Math.floor(totalPrice * 0.3), Math.max(0, totalPrice - 1)),
  );
  const bonusDiscount = useBonuses ? maxBonusDiscount : 0;
  const finalPrice = Math.max(0, totalPrice - bonusDiscount);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!name.trim()) {
      setError("Будь ласка, вкажіть ваше ім'я");
      return;
    }

    if (!isValidUkrainianPhone(phone)) {
      setError(`Вкажіть коректний контактний номер телефону (наприклад: ${resolvedExamplePhone})`);
      return;
    }

    const cleanPhone = normalizeE164Phone(phone);

    if (captchaRequired && !captchaToken) {
      setError("Пройдіть перевірку «Я не робот» над кнопкою замовлення");
      return;
    }

    let fullAddress: string | null = null;
    if (fulfillmentType === "delivery") {
      if (!street.trim()) {
        setError("Оберіть або вкажіть вулицю для доставки");
        return;
      }
      if (!house.trim()) {
        setError("Вкажіть номер будинку");
        return;
      }
      fullAddress = formatWebAddress(street, house, apartment, brand.address.city);
    }

    const orderItems = buildOrderItems(items);
    const tgId = isAuthenticated ? readStoredTelegramId() : null;

    const finalComment = comment.trim();

    const payload: WebOrderCreatePayload = {
      telegram_id: tgId,
      location_id: resolvedLocationId,
      fulfillment_type: fulfillmentType,
      delivery_address: fullAddress,
      city: fulfillmentType === "delivery" ? "Київ" : null,
      street: fulfillmentType === "delivery" ? street.trim() || null : null,
      house: fulfillmentType === "delivery" ? house.trim() || null : null,
      apartment: fulfillmentType === "delivery" ? apartment.trim() || null : null,
      contact_name: name.trim(),
      contact_phone: cleanPhone,
      payment_method: paymentMethod,
      scheduled_time: isAsap ? null : scheduledTime.trim() || null,
      comment: finalComment || null,
      bonus_spent: bonusDiscount,
      source: resolvedSource,
      items: orderItems,
      captcha_token: captchaRequired ? captchaToken : null,
    };

    setSubmitting(true);
    try {
      const createdOrder = await submitWebOrder(payload);

      const contacts: SavedCustomer = {
        name: name.trim(),
        phone: cleanPhone,
        street: street.trim(),
        house: house.trim(),
        apartment: apartment.trim(),
      };
      // Збереження даних клієнта для швидких наступних замовлень
      if (saveDetails) rememberCustomer(contacts);

      clearCart();
      try {
        const updatedProf = recordOrderLocally(createdOrder, contacts, bonusDiscount);
        if (onAuthSuccess && isUserAuthenticated(updatedProf)) {
          onAuthSuccess(updatedProf);
        }
        onSuccess(createdOrder, updatedProf);
        onClose();
        return;
      } catch {}
      onSuccess(createdOrder);
      onClose();
    } catch (err: unknown) {
      const message =
        err instanceof Error ? err.message : "Помилка при оформленні замовлення";
      setError(message);
      // Токен капчі одноразовий: для наступної спроби потрібен новий
      if (captchaRequired) {
        setCaptchaToken(null);
        setCaptchaReset((n) => n + 1);
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-xs p-0 sm:p-4 overflow-y-auto animate-in fade-in duration-200">
      <div className="relative bg-[#14171E] rounded-t-3xl sm:rounded-3xl max-w-xl w-full max-h-[92vh] sm:max-h-[88vh] flex flex-col overflow-hidden shadow-2xl border border-white/10 animate-in slide-in-from-bottom-8 sm:zoom-in-95 duration-200 text-[#F1F5F9]">
        {/* Хедер модалки */}
        <div className="shrink-0 p-4 sm:p-5 border-b border-white/10 flex items-center justify-between bg-[#181B22]">
          <div>
            <h2 className="font-display text-xl sm:text-2xl font-bold text-white">
              Оформлення замовлення
            </h2>
            <p className="text-[11px] sm:text-xs text-[#94A3B8] mt-0.5">
              {resolvedBrandTitle} • {resolvedBrandLocationSubtitle}
            </p>
          </div>
          <button
            onClick={onClose}
            type="button"
            className="w-9 h-9 rounded-full bg-[#1E232B] hover:bg-[#282F3B] text-white border border-white/10 flex items-center justify-center font-bold text-sm cursor-pointer shadow-xs active:scale-95"
          >
            ✕
          </button>
        </div>

        {/* Форма */}
        <form onSubmit={handleSubmit} className="flex-1 flex flex-col overflow-hidden">
          <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-5 overscroll-contain">
            <CheckoutBanners
              isAuthenticated={isAuthenticated}
              onRequireAuth={onRequireAuth}
              checkoutNotice={hoursInfo.checkoutNotice}
              error={error}
              isAutofilled={form.isAutofilled}
              onClearSavedData={form.handleClearSavedData}
            />

            {/* Спосіб отримання */}
            <FulfillmentToggle
              fulfillmentType={fulfillmentType}
              setFulfillmentType={form.setFulfillmentType}
            />

            {/* Адресні поля */}
            <AddressFields
              fulfillmentType={fulfillmentType}
              street={street}
              setStreet={form.setStreet}
              house={house}
              setHouse={form.setHouse}
              apartment={apartment}
              setApartment={form.setApartment}
              streetsList={form.streetsList}
              pickupAddress={resolvedPickupAddress}
              pickupWorkingHours={resolvedPickupWorkingHours}
              deliveryWorkingHours={resolvedDeliveryWorkingHours}
            />

            {/* Контактні дані та параметри */}
            <CustomerInfoFields
              name={name}
              setName={form.setName}
              phone={phone}
              onPhoneChange={form.handlePhoneChange}
              onPhoneKeyDown={handlePhoneKeyDown}
              saveDetails={saveDetails}
              setSaveDetails={form.setSaveDetails}
              isAsap={isAsap}
              setIsAsap={form.setIsAsap}
              scheduledTime={scheduledTime}
              setScheduledTime={form.setScheduledTime}
              paymentMethod={paymentMethod}
              setPaymentMethod={form.setPaymentMethod}
              comment={comment}
              setComment={form.setComment}
              isPhoneVerified={Boolean(userProfile?.is_phone_verified)}
            />

            {/* Бонуси URBAN CLUB */}
            {isAuthenticated && userBonusBalance > 0 && (
              <BonusToggle
                userBonusBalance={userBonusBalance}
                maxBonusDiscount={maxBonusDiscount}
                useBonuses={useBonuses}
                setUseBonuses={setUseBonuses}
                bonusDiscount={bonusDiscount}
              />
            )}
          </div>

          {/* Перевірка «Я не робот» для замовлення без входу */}
          {captchaRequired && captchaConfig?.site_key && (
            <div className="shrink-0 px-4 sm:px-5 pt-3 bg-[#181B22] border-t border-white/10">
              <TurnstileWidget
                siteKey={captchaConfig.site_key}
                action={captchaConfig.action}
                resetSignal={captchaReset}
                onToken={setCaptchaToken}
              />
            </div>
          )}

          {/* Підсумок і кнопка відправки */}
          <CheckoutFooter
            finalPrice={finalPrice}
            totalPrice={totalPrice}
            bonusDiscount={bonusDiscount}
            submitting={submitting}
          />
        </form>
      </div>
    </div>
  );
}
