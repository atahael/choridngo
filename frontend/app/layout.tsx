import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "Choridngo — Turn Music Into Chords.",
  description:
    "Your music, made playable. A private guitar workspace for real audio analysis, synchronized chords, and focused practice.",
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
