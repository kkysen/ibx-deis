/**
 * Links to the documents that things come from, as in ETA's reports:
 * hovering one, or reaching it by keyboard, opens a box with its whole title and its archived copy.
 * Where nothing hovers, a long press opens the box, and a touch outside it closes it.
 */

import { addressOf, archiveOf, type Citation, DOCUMENTS } from "./documents.ts";
import { make } from "./dom.ts";
import * as words from "./strings.ts";

const GAP = 8;
const HOLD = 100; // milliseconds for the pointer to cross from the link into the box
const PRESS = 500; // about how long phones wait before calling a touch a long press

const NEW_TAB = { target: "_blank", rel: "noreferrer" };

/** What closes the open box, as only one is open at a time. */
let close = () => {};

export function cite(citation: Citation, text?: string): HTMLElement {
  const { name, title } = DOCUMENTS[citation.document];
  const link = make(
    "a",
    { href: addressOf(citation), ...NEW_TAB },
    text ?? words.CITED(name, citation.page),
  );
  const archive = archiveOf(citation);
  const copy = archive
    ? [
        " ",
        make(
          "span",
          { className: "source-archive" },
          words.ARCHIVED.before,
          make(
            "a",
            {
              href: archive.href,
              ...NEW_TAB,
              aria: { label: words.ARCHIVED_COPY(title, archive.date) },
            },
            archive.date,
          ),
          words.ARCHIVED.after,
        ),
      ]
    : [];
  // It's on top of everything, wherever the link is, and the next stop of the keyboard after it.
  const tip = make("span", { className: "source-tip", popover: "manual" }, title, ...copy);
  const cited = make("span", { className: "cited" }, link, tip);

  let closing: ReturnType<typeof setTimeout> | undefined;
  let pressing: ReturnType<typeof setTimeout> | undefined;
  let pressed = false; // whether this touch opened the box, so that it doesn't follow the link too

  const place = () => {
    const from = link.getBoundingClientRect();
    const { offsetWidth: width, offsetHeight: height } = tip;
    const below = from.bottom + GAP;
    const above = from.top - GAP - height;
    const top = below + height <= innerHeight - GAP || above < GAP ? below : above;
    const middle = from.left + (from.width - width) / 2;
    tip.style.top = `${top}px`;
    tip.style.left = `${Math.max(GAP, Math.min(middle, innerWidth - width - GAP))}px`;
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.key !== "Escape") return;
    event.stopPropagation(); // or it would close the panel too
    if (tip.contains(document.activeElement)) link.focus();
    hide();
  };
  const onTouch = (event: TouchEvent) => {
    if (!(event.target instanceof Node && cited.contains(event.target))) hide();
  };
  const hide = () => {
    clearTimeout(closing);
    document.removeEventListener("scroll", place, true);
    document.removeEventListener("keydown", onKey, true);
    document.removeEventListener("touchstart", onTouch);
    if (tip.matches(":popover-open")) tip.hidePopover();
  };
  const show = () => {
    clearTimeout(closing);
    if (tip.matches(":popover-open") || !cited.isConnected) return;
    close();
    close = hide;
    tip.showPopover();
    place();
    document.addEventListener("scroll", place, { capture: true, passive: true });
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("touchstart", onTouch, { passive: true });
  };
  const press = () => {
    clearTimeout(pressing);
    pressed = true;
    show();
  };

  cited.addEventListener("pointerenter", ({ pointerType }) => {
    if (pointerType !== "touch") show();
  });
  cited.addEventListener("pointerleave", ({ pointerType }) => {
    if (pointerType === "touch") return;
    clearTimeout(closing);
    closing = setTimeout(hide, HOLD);
  });
  cited.addEventListener("focusin", () => {
    if (cited.querySelector(":focus-visible")) show();
  });
  cited.addEventListener("focusout", ({ relatedTarget }) => {
    if (!(relatedTarget instanceof Node && cited.contains(relatedTarget))) hide();
  });
  link.addEventListener(
    "touchstart",
    () => {
      pressed = false;
      clearTimeout(pressing);
      pressing = setTimeout(press, PRESS); // iOS doesn't say that a press is long
    },
    { passive: true },
  );
  for (const kind of ["touchend", "touchmove", "touchcancel"] as const) {
    link.addEventListener(kind, () => clearTimeout(pressing), { passive: true });
  }
  link.addEventListener("contextmenu", (event) => {
    if (matchMedia("(hover: hover)").matches) return;
    event.preventDefault(); // Android does
    press();
  });
  link.addEventListener("click", (event) => {
    if (pressed) event.preventDefault();
    pressed = false;
  });
  return cited;
}

/** A line with links to all that something comes from. */
export const sources = (citations: readonly Citation[]): HTMLElement =>
  make(
    "p",
    { className: "note sources" },
    words.SOURCE(citations.length),
    ...citations.flatMap((each, i) => [words.BETWEEN(i, citations.length), cite(each)]),
  );
