import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CacheLab — Configurable Cache Simulator",
  description: "Interactive configurable cache simulator and experimental analysis suite",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light">
      <body>{children}</body>
    </html>
  );
}
