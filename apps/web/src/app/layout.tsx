import type { Metadata, Viewport } from "next";
import "./globals.css";
import { AccessibilityEffects } from "@/components/AccessibilityEffects";
import { AccessibilityBar } from "@/components/AccessibilityBar";
import { PwaBootstrap } from "@/components/PwaBootstrap";
import { ReplayMode } from "@/components/ReplayMode";

export const metadata: Metadata = {
  title: "VidyaQuest — Learn. Level up. In your language.",
  description:
    "Offline-capable, multimodal, self-correcting RPG learning system powered by Verified Graph-CRAG. GHCI 27 — Problem Statement 2: Accessible Learning.",
  manifest: "/manifest.json",
};

export const viewport: Viewport = {
  themeColor: "#4f46e5",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">
        <AccessibilityEffects />
        <PwaBootstrap />
        <ReplayMode />
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-indigo-600 focus:px-3 focus:py-2 focus:text-white"
        >
          Skip to content
        </a>
        <AccessibilityBar />
        <main id="main" className="vq-reading-column mx-auto w-full max-w-5xl px-4 py-8">
          {children}
        </main>
      </body>
    </html>
  );
}
