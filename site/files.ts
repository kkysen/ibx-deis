/**
 * Where this version of the page keeps its files.
 *
 * It's a folder named after what's in them, since browsers keep files for a while:
 * under names that never change, a new page could get the map's old cells, and draw them wrong.
 */

export const FILES = new URL(".", import.meta.url).href;

/** Loads the page again if there's a newer version, whose files have replaced this one's. */
export async function reloadIfOld(): Promise<void> {
  const found = await fetch(location.pathname, { cache: "reload" }).catch(() => undefined);
  if (!found?.ok) return;
  const folder = new URL(FILES).pathname.split("/").at(-2) ?? "";
  if (!(await found.text()).includes(folder)) location.reload();
}
