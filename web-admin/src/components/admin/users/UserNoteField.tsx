import { useState } from "react";
import { haptic } from "@/telegram/sdk";

interface UserNoteFieldProps {
  initialNote: string;
  isUpdating: boolean;
  onSaveNote: (note: string) => void;
}

/** Примітка до профілю клієнта: кнопка «Зберегти» з'являється, лише коли текст змінено. */
export function UserNoteField({ initialNote, isUpdating, onSaveNote }: UserNoteFieldProps) {
  const [note, setNote] = useState(initialNote);
  const [isNoteDirty, setIsNoteDirty] = useState(false);

  return (
    <div className="mt-3 border-t pt-2.5" style={{ borderColor: "var(--app-border)" }}>
      <div className="flex items-center justify-between mb-1">
        <label className="text-[11px] font-semibold opacity-70">
          📝 Примітка до профілю (надходить менеджеру для підтвердження):
        </label>
        {isNoteDirty && (
          <button
            onClick={() => {
              haptic("medium");
              onSaveNote(note);
              setIsNoteDirty(false);
            }}
            disabled={isUpdating}
            className="app-press rounded-lg px-2 py-0.5 text-[11px] font-bold"
            style={{
              background: "var(--tg-theme-button-color)",
              color: "var(--tg-theme-button-text-color)",
            }}
          >
            Зберегти
          </button>
        )}
      </div>
      <textarea
        value={note}
        rows={2}
        placeholder="Наприклад: Постійний клієнт, просить не дзвонити у двері"
        onChange={(e) => {
          setNote(e.target.value);
          setIsNoteDirty(true);
        }}
        className="w-full rounded-xl p-2.5 text-xs outline-none transition focus:ring-2 focus:ring-blue-500"
        style={{ background: "var(--app-surface-2)" }}
      />
    </div>
  );
}
