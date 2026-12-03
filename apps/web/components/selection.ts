"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";

export function useSelection(defaultItem?: string) {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  function select(id: string) {
    const next = new URLSearchParams(params);
    next.set("item", id);
    next.delete("review");
    router.replace(`${path}?${next}`, { scroll: false });
  }
  return [params.get("item") ?? defaultItem, select] as const;
}
