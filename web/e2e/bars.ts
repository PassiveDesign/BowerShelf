// Drawn barcodes and a pretend camera that films them. No real camera is used.
import type { BrowserContext, Page } from "@playwright/test";

/** `body` with its check digit. */
function checked(body: string): string {
  const total = [...body]
    .reverse()
    .reduce((sum, digit, place) => sum + Number(digit) * (place % 2 ? 1 : 3), 0);
  return body + String((10 - (total % 10)) % 10);
}

const digits = (count: number) =>
  String(Math.floor(Math.random() * 10 ** count)).padStart(count, "0");

/** A valid EAN-13 that no other test uses. */
export const ean13 = () => checked(`20${digits(10)}`);

/** A valid EAN-13 whose first digits tell the pretend shop what to call it. */
export const shopCode = (first: "401" | "402" | "403") => checked(first + digits(9));

/** A valid ISBN-13 that no other test uses. */
export const isbn = () => checked(`979${digits(9)}`);

/** A valid UPC-A that no other test uses. */
export const upcA = () => checked(`4${digits(10)}`);

const LEFT = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"];
const PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"];
const right = (digit: string) => [...LEFT[Number(digit)]!].map((bit) => (bit === "1" ? "0" : "1")).join("");
const even = (digit: string) => [...right(digit)].reverse().join("");

/** The 95 modules of a barcode, 1 for a bar. A UPC-A is drawn as the EAN-13 with a leading 0. */
export function bars(code: string): string {
  const full = code.padStart(13, "0");
  const parity = PARITY[Number(full[0])]!;
  const first = [...full.slice(1, 7)].map((digit, place) =>
    parity[place] === "L" ? LEFT[Number(digit)] : even(digit),
  );
  return `101${first.join("")}01010${[...full.slice(7)].map(right).join("")}101`;
}

/** A camera that films the bars, or a white wall for "". It counts how often it is asked for. */
export async function film(target: Page | BrowserContext, modules: string): Promise<void> {
  await target.addInitScript((seen) => {
    const counted = window as unknown as { cameraAsked: number };
    counted.cameraAsked = 0;
    navigator.mediaDevices.getUserMedia = async () => {
      counted.cameraAsked += 1;
      const canvas = document.createElement("canvas");
      canvas.width = 640;
      canvas.height = 480;
      const draw = canvas.getContext("2d")!;
      let turn = 0;
      const paint = () => {
        draw.fillStyle = "#fff";
        draw.fillRect(0, 0, 640, 480);
        draw.fillStyle = "#000";
        const start = 130 + (turn++ % 3);
        [...seen].forEach((bit, place) => {
          if (bit === "1") draw.fillRect(start + place * 4, 120, 4, 240);
        });
      };
      paint();
      setInterval(paint, 50);
      return canvas.captureStream();
    };
  }, modules);
}

/** The reader's two files. */
export const READER = /\/assets\/(reader\.worker|zxing_reader)-/;
