import { useState } from "react";

/** Звукові сповіщення: вибір офіціанта зберігається в браузері між перезапусками. */
export function useSoundSetting() {
  const [soundEnabled, setSoundEnabled] = useState<boolean>(() => {
    const saved = localStorage.getItem("pos_sound_enabled");
    return saved !== null ? saved === "true" : true;
  });

  const toggleSound = () => {
    setSoundEnabled((prev) => {
      const next = !prev;
      localStorage.setItem("pos_sound_enabled", String(next));
      return next;
    });
  };

  return { soundEnabled, toggleSound };
}
