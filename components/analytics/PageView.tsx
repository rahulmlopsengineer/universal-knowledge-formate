"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { recordProductEvent } from "@/lib/ukf/analytics";

export function PageViewAnalytics() {
  const pathname = usePathname();
  useEffect(() => {
    recordProductEvent("page_view");
  }, [pathname]);
  return null;
}
