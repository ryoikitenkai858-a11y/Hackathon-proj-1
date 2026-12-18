/**
 * Applies persisted accessibility prefs to <html> data-attributes.
 * Runs as a client component so SSR markup stays consistent after mount.
 */
"use client";

import { useEffect } from "react";
import { useAccessibility } from "@/store/accessibility";

export function AccessibilityEffects() {
  const {
    dyslexiaFont,
    highContrast,
    calmMode,
    bionicReading,
    fontScale,
  } = useAccessibility();

  useEffect(() => {
    void useAccessibility.persist.rehydrate();
    const root = document.documentElement;
    root.dataset.dyslexiaFont = dyslexiaFont ? "on" : "off";
    root.dataset.highContrast = highContrast ? "on" : "off";
    root.dataset.calmMode = calmMode ? "on" : "off";
    root.dataset.bionic = bionicReading ? "on" : "off";
    root.style.fontSize = `${fontScale}%`;
  }, [dyslexiaFont, highContrast, calmMode, bionicReading, fontScale]);

  return null;
}
