import type { Metadata } from "next";
import "./globals.css";
import { Footer, Navbar } from "@/components/layout";
export const metadata: Metadata = { title: "UKF — Your Knowledge. One Portable Format.", description: "Transform documents into structured, reusable knowledge packages." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body><Navbar />{children}<Footer /></body></html>; }
