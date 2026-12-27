import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Twiggy Genie | Good food. Great mood.",
  description: "Discover restaurants, explore menus and order with Twiggy Genie, your AI-powered food companion.",
  applicationName: "Twiggy Genie",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
