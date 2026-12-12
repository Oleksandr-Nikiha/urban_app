import { useState } from "react";
import { haptic } from "@/telegram/sdk";

interface BonusPanelOptions {
  onAdjustBonuses?: (adjustment: number, reason: string) => void;
  onSetBonusBalance?: (balance: number, reason: string) => void;
}

/**
 * Стан панелі керування бонусами клієнта. Живе в картці, а не в самій панелі, щоб закриття
 * панелі не стирало введену кількість, причину й розгорнуту історію.
 */
export function useBonusPanel({ onAdjustBonuses, onSetBonusBalance }: BonusPanelOptions) {
  const [showBonusModal, setShowBonusModal] = useState(false);
  const [bonusAmount, setBonusAmount] = useState("");
  const [bonusReason, setBonusReason] = useState("");
  const [showBonusHistory, setShowBonusHistory] = useState(false);

  const handleAddBonuses = () => {
    const val = Math.abs(parseInt(bonusAmount.trim(), 10));
    if (!val || isNaN(val)) return;
    haptic("medium");
    onAdjustBonuses?.(val, bonusReason.trim() || "Нарахування адміністратором");
    setBonusAmount("");
    setBonusReason("");
  };

  const handleDeductBonuses = () => {
    const val = Math.abs(parseInt(bonusAmount.trim(), 10));
    if (!val || isNaN(val)) return;
    haptic("medium");
    onAdjustBonuses?.(-val, bonusReason.trim() || "Списання адміністратором");
    setBonusAmount("");
    setBonusReason("");
  };

  const handleSetBalance = () => {
    const val = parseInt(bonusAmount.trim(), 10);
    if (isNaN(val) || val < 0) return;
    haptic("medium");
    onSetBonusBalance?.(val, bonusReason.trim() || "Встановлення балансу");
    setBonusAmount("");
    setBonusReason("");
  };

  return {
    showBonusModal,
    setShowBonusModal,
    bonusAmount,
    setBonusAmount,
    bonusReason,
    setBonusReason,
    showBonusHistory,
    setShowBonusHistory,
    handleAddBonuses,
    handleDeductBonuses,
    handleSetBalance,
  };
}

export type BonusPanelState = ReturnType<typeof useBonusPanel>;
