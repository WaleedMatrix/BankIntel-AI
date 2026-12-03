"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { staticNavigation } from "@/lib/navigation";

export function useSelection(defaultItem?: string) {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  function select(id: string) {
    const next = new URLSearchParams(params);
    next.set("item", id);
    next.delete("review");
    const href = `${path}?${next}`;
    if (staticNavigation) {
      window.history.replaceState(null, "", href);
    } else {
      router.replace(href, { scroll: false });
    }
  }
  return [params.get("item") ?? defaultItem, select] as const;
}
