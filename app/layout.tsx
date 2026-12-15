import type { Metadata } from "next";
import "./globals.css";
import "./theme.css";
import { Footer, Navbar } from "@/components/layout";
import { PageViewAnalytics } from "@/components/analytics/PageView";
import { AdProvider } from "@/components/ads/AdProvider";
const canonicalBase = process.env.NEXT_PUBLIC_SITE_URL;
export const metadata: Metadata = { ...(canonicalBase ? { metadataBase: new URL(canonicalBase) } : {}), title: "UKF — Your Knowledge. One Portable Format.", description: "Transform documents into structured, reusable knowledge packages." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body><AdProvider><PageViewAnalytics/><Navbar />{children}<Footer /></AdProvider></body></html>; }
