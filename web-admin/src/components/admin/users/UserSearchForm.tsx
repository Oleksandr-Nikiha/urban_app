interface UserSearchFormProps {
  searchInput: string;
  setSearchInput: (value: string) => void;
  onSubmit: (e: React.FormEvent) => void;
  /** Хрестик у полі: стирає і введений текст, і застосований пошук */
  onClear: () => void;
}

/** Пошук клієнтів за номером телефону, ім'ям або Telegram ID. */
export function UserSearchForm({ searchInput, setSearchInput, onSubmit, onClear }: UserSearchFormProps) {
  return (
    <form onSubmit={onSubmit} className="flex gap-2">
      <div className="relative flex-1">
        <input
          type="text"
          placeholder="Номер телефону (+380...), ім'я або Telegram ID"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          className="w-full rounded-xl p-3 pr-8 text-xs font-medium outline-none transition focus:ring-2 focus:ring-blue-500"
          style={{ background: "var(--app-surface-2)" }}
        />
        {searchInput && (
          <button
            type="button"
            onClick={onClear}
            className="absolute right-2.5 top-1/2 -translate-y-1/2 text-sm opacity-40 hover:opacity-100"
          >
            ✕
          </button>
        )}
      </div>
      <button
        type="submit"
        className="app-press rounded-xl px-4 py-2.5 text-xs font-semibold"
        style={{
          background: "var(--tg-theme-button-color)",
          color: "var(--tg-theme-button-text-color)",
        }}
      >
        🔍 Пошук
      </button>
    </form>
  );
}
