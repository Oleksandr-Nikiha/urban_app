import { useEffect, useState } from "react";
import { fetchDeliveryAddresses } from "../../api/client.ts";
import { brand } from "../../brand/index.ts";
import type { DeliveryAddress } from "../../types/catalog.ts";
import {
  CUSTOMER_STORAGE_KEY,
  isUserAuthenticated,
  type SavedCustomer,
  type UserProfile,
} from "../../types/user.ts";
import { parseAddressString } from "../../utils/address.ts";
import { formatPhoneNumber, formatPhoneOnInput } from "../../utils/phone.ts";

interface CheckoutFormOptions {
  isOpen: boolean;
  isAuthenticated: boolean;
  userProfile?: UserProfile | null;
}

/**
 * Стан форми чекауту: спосіб отримання, адреса, контакти, оплата, час, коментар.
 * При відкритті модалки підтягує довідник вулиць і автозаповнює контакти: пріоритет у даних
 * авторизованого профілю, інакше — збережений на пристрої клієнт (CUSTOMER_STORAGE_KEY).
 */
export function useCheckoutForm({ isOpen, isAuthenticated, userProfile }: CheckoutFormOptions) {
  const [fulfillmentType, setFulfillmentType] = useState<"delivery" | "pickup">("delivery");
  const [street, setStreet] = useState("");
  const [house, setHouse] = useState("");
  const [apartment, setApartment] = useState("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [paymentMethod, setPaymentMethod] = useState<"cash" | "card">("cash");
  const [scheduledTime, setScheduledTime] = useState("");
  const [isAsap, setIsAsap] = useState(true);
  const [comment, setComment] = useState("");
  const [saveDetails, setSaveDetails] = useState(true);
  const [isAutofilled, setIsAutofilled] = useState(false);
  const [streetsList, setStreetsList] = useState<DeliveryAddress[]>([]);

  // Завантаження збережених контактів та адресного довідника
  useEffect(() => {
    if (isOpen) {
      fetchDeliveryAddresses(brand.deliveryCity)
        .then(setStreetsList)
        .catch(() => setStreetsList([]));

      // Пріоритет: дані авторизованого профілю
      if (userProfile && isUserAuthenticated(userProfile)) {
        let loadedAny = false;
        if (userProfile.name && !name) {
          setName(userProfile.name);
          loadedAny = true;
        }
        if (userProfile.phone && !phone) {
          setPhone(formatPhoneNumber(userProfile.phone));
          loadedAny = true;
        }
        if (userProfile.street && !street) {
          const parsedAddr = userProfile.house
            ? { street: userProfile.street, house: userProfile.house, apartment: userProfile.apartment }
            : parseAddressString(userProfile.street);
          setStreet(parsedAddr.street);
          if (parsedAddr.house && !house) setHouse(parsedAddr.house);
          if (parsedAddr.apartment && !apartment) setApartment(parsedAddr.apartment);
          loadedAny = true;
        }
        if (userProfile.house && !house) {
          setHouse(userProfile.house);
          loadedAny = true;
        }
        if (userProfile.apartment && !apartment) {
          setApartment(userProfile.apartment);
          loadedAny = true;
        }
        if (loadedAny) {
          setIsAutofilled(true);
        }
        return;
      }

      try {
        const saved = localStorage.getItem(CUSTOMER_STORAGE_KEY);
        if (saved) {
          const data: SavedCustomer = JSON.parse(saved);
          let loadedAny = false;
          if (data.name && !name) {
            setName(data.name);
            loadedAny = true;
          }
          if (data.phone && !phone) {
            setPhone(formatPhoneNumber(data.phone));
            loadedAny = true;
          }
          if (data.street && !street) {
            setStreet(data.street);
            loadedAny = true;
          }
          if (data.house && !house) {
            setHouse(data.house);
            loadedAny = true;
          }
          if (data.apartment && !apartment) {
            setApartment(data.apartment);
            loadedAny = true;
          }
          if (loadedAny) {
            setIsAutofilled(true);
          }
        }
      } catch (err) {
        console.error("Помилка читання збережених даних", err);
      }
    }
  }, [isOpen, isAuthenticated, userProfile]);

  const handlePhoneChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const formatted = formatPhoneOnInput(e.target.value, phone);
    setPhone(formatted);
  };

  const handleClearSavedData = () => {
    try {
      localStorage.removeItem(CUSTOMER_STORAGE_KEY);
    } catch {}
    setName("");
    setPhone("");
    setStreet("");
    setHouse("");
    setApartment("");
    setIsAutofilled(false);
  };

  return {
    fulfillmentType,
    setFulfillmentType,
    street,
    setStreet,
    house,
    setHouse,
    apartment,
    setApartment,
    name,
    setName,
    phone,
    paymentMethod,
    setPaymentMethod,
    scheduledTime,
    setScheduledTime,
    isAsap,
    setIsAsap,
    comment,
    setComment,
    saveDetails,
    setSaveDetails,
    isAutofilled,
    streetsList,
    handlePhoneChange,
    handleClearSavedData,
  };
}
