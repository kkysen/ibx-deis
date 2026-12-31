/** Saves the current view as a file. */

import regular from "@fontsource/open-sans/files/open-sans-latin-400-normal.woff2" with {
  type: "file",
};
import bold from "@fontsource/open-sans/files/open-sans-latin-700-normal.woff2" with {
  type: "file",
};

import { FILES } from "./files.ts";

export const FONTS = [
  { weight: "400", file: regular },
  { weight: "700", file: bold },
];

async function dataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

/** The map's font inside the file, since a picture can't load anything from outside. */
export async function fontCss(): Promise<string> {
  const faces = FONTS.map(async ({ weight, file }) => {
    const found = await fetch(new URL(file, FILES));
    if (!found.ok) throw new Error(`${file}: ${found.status}`);
    const url = await dataUrl(new Blob([await found.arrayBuffer()], { type: "font/woff2" }));
    return `@font-face{font-family:"Open Sans";font-weight:${weight};src:url(${url}) format("woff2")}`;
  });
  return (await Promise.all(faces)).join("");
}

export function download(blob: Blob, name: string): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

export const svgBlob = (svg: string): Blob => new Blob([svg], { type: "image/svg+xml" });

async function draw(image: HTMLImageElement, width: number, height: number): Promise<Blob | null> {
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = [width, height];
  const context = canvas.getContext("2d");
  if (!context) return null;
  context.fillStyle = "#fff";
  context.fillRect(0, 0, width, height);
  context.drawImage(image, 0, 0, width, height);
  // A canvas past the browser's limit stays empty, without an error.
  if (context.getImageData(width - 1, height - 1, 1, 1).data[3] !== 255) return null;
  return new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
}

export interface Picture {
  blob: Blob;
  width: number;
  height: number;
}

/** A PNG of an SVG, made smaller if the browser can't hold that size. */
export async function toPng(svg: string, width: number, height: number): Promise<Picture> {
  const url = URL.createObjectURL(svgBlob(svg));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    for (let part = 1; part >= 0.25; part /= 2) {
      const [w, h] = [Math.round(width * part), Math.round(height * part)];
      const blob = await draw(image, w, h).catch(() => null);
      if (blob) return { blob, width: w, height: h };
    }
  } finally {
    URL.revokeObjectURL(url);
  }
  throw new Error("no canvas size worked");
}
