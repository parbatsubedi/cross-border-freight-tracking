import type { Metadata, Viewport } from "next";
import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "FreightTrack — Cross-Border Freight Visibility",
  description: "Real-time cargo tracking on the Nepal–China corridor for Nepalese importers and exporters.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#1f5bbf" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
