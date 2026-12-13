import { useEffect, useRef, useState } from "react";
import { fetchCurrentShift, fetchPosOrders } from "../api/client";
import type { PosOrder, PosShift } from "../types";
import { playNewOrderChime, playReadyChime } from "../utils/audio";

/**
 * Чеки закладу і касова зміна: завантаження при зміні закладу чи розблокуванні та тихе
 * оновлення кожні 10 с. Нове замовлення або перехід у «Готово» лунає звуком (якщо він увімкнений).
 */
export function usePosOrders(locationId: number, isLocked: boolean, soundEnabled: boolean) {
  // Cash Shift Management
  const [shiftData, setShiftData] = useState<{
    isOpen: boolean;
    shift: PosShift | null;
  }>({
    isOpen: false,
    shift: null,
  });

  // Orders list and audio tracking
  const [orders, setOrders] = useState<PosOrder[]>([]);
  const prevOrdersRef = useRef<PosOrder[]>([]);
  const isFirstLoadRef = useRef<boolean>(true);

  const loadShift = () => {
    fetchCurrentShift(locationId)
      .then((res) => {
        setShiftData({
          isOpen: res.is_open,
          shift: res.shift || null,
        });
      })
      .catch((err) => console.error("Error loading shift:", err));
  };

  const loadOrders = (isInitial = false) => {
    fetchPosOrders(locationId)
      .then((data) => {
        if (!isInitial && !isFirstLoadRef.current && soundEnabled) {
          const prev = prevOrdersRef.current;
          const prevIds = new Set(prev.map((o) => o.id));

          // Check if brand new order arrived
          const hasNewOrder = data.some((o) => !prevIds.has(o.id));

          // Check if an existing order just turned 'ready'
          const hasOrderTurnedReady = data.some((o) => {
            const old = prev.find((p) => p.id === o.id);
            return old && old.status !== "ready" && o.status === "ready";
          });

          if (hasOrderTurnedReady) {
            playReadyChime();
          } else if (hasNewOrder) {
            playNewOrderChime();
          }
        }

        prevOrdersRef.current = data;
        if (isInitial) {
          isFirstLoadRef.current = false;
        }
        setOrders(data);
      })
      .catch((err) => console.error("Error loading orders:", err));
  };

  // Load shift & orders on location change or unlock
  useEffect(() => {
    if (isLocked) return;
    isFirstLoadRef.current = true;
    loadOrders(true);
    loadShift();
  }, [locationId, isLocked]);

  // Periodic silent auto-refresh (every 10s)
  useEffect(() => {
    if (isLocked) return;
    const interval = setInterval(() => {
      loadOrders(false);
      loadShift();
    }, 10000);
    return () => clearInterval(interval);
  }, [locationId, soundEnabled, isLocked]);

  return { orders, shiftData, loadOrders, loadShift };
}
