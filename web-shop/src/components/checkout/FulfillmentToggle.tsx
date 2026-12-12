interface FulfillmentToggleProps {
  fulfillmentType: "delivery" | "pickup";
  setFulfillmentType: (value: "delivery" | "pickup") => void;
}

/** Перемикач «Доставка / Самовивіз». */
export function FulfillmentToggle({ fulfillmentType, setFulfillmentType }: FulfillmentToggleProps) {
  return (
    <div className="space-y-2">
      <label className="block text-xs font-bold uppercase tracking-wider text-[#94A3B8]">
        Спосіб отримання
      </label>
      <div className="grid grid-cols-2 gap-3 p-1.5 bg-[#121417] rounded-2xl border border-white/10">
        <button
          type="button"
          onClick={() => setFulfillmentType("delivery")}
          className={`py-3 px-4 rounded-xl text-sm font-bold transition-all cursor-pointer flex items-center justify-center gap-2 ${
            fulfillmentType === "delivery"
              ? "bg-[#222731] text-white shadow-sm border border-white/10"
              : "text-[#94A3B8] hover:text-white"
          }`}
        >
          <span>🛵</span>
          <span>Доставка</span>
        </button>
        <button
          type="button"
          onClick={() => setFulfillmentType("pickup")}
          className={`py-3 px-4 rounded-xl text-sm font-bold transition-all cursor-pointer flex items-center justify-center gap-2 ${
            fulfillmentType === "pickup"
              ? "bg-[#222731] text-white shadow-sm border border-white/10"
              : "text-[#94A3B8] hover:text-white"
          }`}
        >
          <span>🛍️</span>
          <span>Самовивіз</span>
        </button>
      </div>
    </div>
  );
}
