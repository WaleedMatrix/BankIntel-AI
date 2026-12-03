export const staticNavigation = process.env.NEXT_PUBLIC_BANKINTEL_STATIC_NAVIGATION === "1";

export function staticHref(href: string): string {
  return href.replace(/^\/(?!\/)([^?#]*[^/?#])(?=[?#]|$)/, "/$1/");
}
