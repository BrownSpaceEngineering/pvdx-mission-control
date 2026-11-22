import { DISPLAY_HEIGHT, DISPLAY_WIDTH, packGray4 } from "@/lib/display";

export function canvasToBitmapBytes(source: HTMLCanvasElement): Uint8Array<ArrayBuffer> {
  const off = document.createElement("canvas");
  off.width = DISPLAY_WIDTH;
  off.height = DISPLAY_HEIGHT; // assuming no rotation
  const ctx = off.getContext("2d")!;
  ctx.fillStyle = "#ffffff"; // so that transparent pixels become white
  ctx.fillRect(0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT);
  ctx.drawImage(source, 0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT);

  const { data } = ctx.getImageData(0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT);
  const gray = new Uint8Array(DISPLAY_WIDTH * DISPLAY_HEIGHT);
  for (let i = 0; i < gray.length; i++) {
    const r = data[i * 4], g = data[i * 4 + 1], b = data[i * 4 + 2];
    gray[i] = Math.round(0.299 * r + 0.587 * g + 0.114 * b);
  }
  return packGray4(gray);
}
