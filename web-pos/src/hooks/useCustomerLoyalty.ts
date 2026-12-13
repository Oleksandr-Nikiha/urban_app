import { useState } from "react";
import { lookupCustomer } from "../api/client";
import type { CustomerData } from "../types";

/**
 * Гість URBAN CLUB у чеку: пошук за телефоном, списання бонусів, реєстрація нового гостя.
 * `cartSum` — поточна сума чека (від неї залежить, скільки бонусів можна списати).
 */
export function useCustomerLoyalty(cartSum: number) {
  const [customerQuery, setCustomerQuery] = useState("");
  const [customer, setCustomer] = useState<CustomerData | null>(null);
  const [bonusSpent, setBonusSpent] = useState<number>(0);
  const [isRegisterCustomerModalOpen, setIsRegisterCustomerModalOpen] = useState(false);
  const [registerInitialPhone, setRegisterInitialPhone] = useState("");

  // Loyalty lookup
  const lookup = async () => {
    if (!customerQuery.trim()) return;
    try {
      const res = await lookupCustomer(customerQuery);
      setCustomer(res);
    } catch (err) {
      console.error(err);
    }
  };

  const toggleBonus = () => {
    if (!customer) return;
    if (bonusSpent > 0) {
      setBonusSpent(0);
    } else {
      const toSpend = Math.min(cartSum, customer.bonus_balance);
      setBonusSpent(toSpend);
    }
  };

  const clearCustomer = () => {
    setCustomer(null);
    setCustomerQuery("");
    setBonusSpent(0);
  };

  const openRegisterModal = (phone?: string) => {
    setRegisterInitialPhone(phone || customerQuery || "");
    setIsRegisterCustomerModalOpen(true);
  };

  const closeRegisterModal = () => setIsRegisterCustomerModalOpen(false);

  const onCustomerRegistered = (newCust: CustomerData) => {
    setCustomer(newCust);
    if (newCust.phone) setCustomerQuery(newCust.phone);
  };

  return {
    customerQuery,
    setCustomerQuery,
    customer,
    bonusSpent,
    lookup,
    toggleBonus,
    clearCustomer,
    isRegisterCustomerModalOpen,
    registerInitialPhone,
    openRegisterModal,
    closeRegisterModal,
    onCustomerRegistered,
  };
}
