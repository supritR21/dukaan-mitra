import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DukaanMitra | Your AI Business Partner",
  description: "Speak naturally. Manage effortlessly. Grow intelligently.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
