/**
 * Where this version of the page keeps its files.
 *
 * It's a folder named after what's in them, since browsers keep files for a while:
 * under names that never change, a new page could get the map's old cells, and draw them wrong.
 */

export const FILES = new URL(".", import.meta.url).href;

/** Whether there's a newer version, whose files have replaced this one's. */
export async function isOld(): Promise<boolean> {
  const page = location.pathname + location.search;
  // This also replaces the page that the browser kept, so that loading it again gets the new one.
  const found = await fetch(page, { cache: "no-cache" }).catch(() => undefined);
  if (!found?.ok) return false;
  const folder = new URL(FILES).pathname.split("/").at(-2) ?? "";
  return !(await found.text()).includes(folder);
}
