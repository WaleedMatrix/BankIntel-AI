import NextLink from "next/link";
import type { ComponentPropsWithRef } from "react";
import { staticHref, staticNavigation } from "@/lib/navigation";

type Props = ComponentPropsWithRef<"a"> & { href: string; scroll?: boolean };

export function WorkspaceLink({ href, scroll, ...props }: Props) {
  if (staticNavigation) {
    // Resolve the exported HTML directly on static hosts with no Next.js server.
    return <a href={staticHref(href)} {...props} />;
  }
  return <NextLink href={href} scroll={scroll} {...props} />;
}
