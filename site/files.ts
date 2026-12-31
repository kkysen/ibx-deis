/**
 * Where this version of the page keeps its files.
 *
 * It's a folder named after what's in them, since browsers keep files for a while:
 * under names that never change, a new page could get the map's old cells, and draw them wrong.
 */

export const FILES = new URL(".", import.meta.url).href;

/**
 * Gets one of those files, from the browser's own copy if it has one, however old.
 * GitHub Pages has browsers ask again after 10 minutes, but a file in that folder never changes.
 */
export async function file(name: string, folder = FILES): Promise<Response> {
  const found = await fetch(new URL(name, folder), { cache: "force-cache" });
  if (!found.ok) throw new Error(`${name}: ${found.status}`);
  return found;
}

/** The folder of the newest version, if that isn't this one. */
export async function newerFiles(): Promise<string | undefined> {
  const page = location.pathname + location.search;
  // This also replaces the page that the browser kept, so that loading it again gets the new one.
  const found = await fetch(page, { cache: "no-cache" }).catch(() => undefined);
  if (!found?.ok) return undefined;
  const [newest] = /files-[^/"]+/.exec(await found.text()) ?? [];
  return newest && !FILES.endsWith(`/${newest}/`) ? newest : undefined;
}

/** Switches to a newer version, or returns false if that was already tried and got an old one again. */
export function switchTo(newest: string): boolean {
  if (sessionStorage.getItem("switched-to") === newest) return false;
  sessionStorage.setItem("switched-to", newest);
  location.reload();
  return true;
}
