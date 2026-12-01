// Root layout for the single centered panel.
import type { ReactNode } from "react";
import "./globals.css";
export const metadata = { title: "Search KG" };
export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
