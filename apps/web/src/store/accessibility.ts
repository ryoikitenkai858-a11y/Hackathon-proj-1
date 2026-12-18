/**
 * Zustand persisted accessibility preferences (spec §11.3).
 * These toggles must actually work across the entire app.
 */
import { create } from "zustand";
import { persist } from "zustand/middleware";

export type FontScale = 100 | 115 | 130 | 150;
export type PresetName =
  | "Default"
  | "Vernacular Bridge"
  | "ADHD Focus"
  | "Dyslexia Friendly"
  | "Voice-First";

export interface AccessibilityState {
  dyslexiaFont: boolean;
  highContrast: boolean;
  calmMode: boolean;
  bionicReading: boolean;
  autoReadAloud: boolean;
  fontScale: FontScale;
  codeMixNativePct: number; // 0..90 live code-mix slider
  audioOnly: boolean;
  set: (patch: Partial<Omit<AccessibilityState, "set" | "applyPreset">>) => void;
  applyPreset: (preset: PresetName) => void;
}

const PRESETS: Record<
  PresetName,
  Partial<Omit<AccessibilityState, "set" | "applyPreset">>
> = {
  Default: {},
  "Vernacular Bridge": { codeMixNativePct: 80, autoReadAloud: true },
  "ADHD Focus": { calmMode: true, bionicReading: true, fontScale: 115 },
  "Dyslexia Friendly": {
    dyslexiaFont: true,
    bionicReading: true,
    fontScale: 130,
    calmMode: true,
  },
  "Voice-First": { autoReadAloud: true, audioOnly: true, codeMixNativePct: 70 },
};

export const useAccessibility = create<AccessibilityState>()(
  persist(
    (set) => ({
      dyslexiaFont: false,
      highContrast: false,
      calmMode: false,
      bionicReading: false,
      autoReadAloud: false,
      fontScale: 100,
      codeMixNativePct: 70,
      audioOnly: false,
      set: (patch) => set(patch),
      applyPreset: (preset) => set(PRESETS[preset]),
    }),
    {
      name: "vidyaquest-accessibility",
      // Rehydrate after mount (see AccessibilityEffects) so server HTML and
      // the first client render match — zero hydration console errors.
      skipHydration: true,
    },
  ),
);
