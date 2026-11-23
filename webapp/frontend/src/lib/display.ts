export const DISPLAY_WIDTH = 256;
export const DISPLAY_HEIGHT = 64;
export const DISPLAY_LEVELS = 16;

export const HIGH_NIBBLE_FIRST = true;

function grayToLevel(gray: number): number {
  return Math.round(gray / 17);
}

export function packGray4(gray: Uint8Array): Uint8Array<ArrayBuffer> {
  if (gray.length !== DISPLAY_WIDTH * DISPLAY_HEIGHT) {
    throw new Error(`Expected ${DISPLAY_WIDTH * DISPLAY_HEIGHT} pixels, got ${gray.length}`);
  }
  const packed = new Uint8Array(gray.length / 2);
  for (let i = 0; i < packed.length; i++) {
    const left = grayToLevel(gray[2 * i]);
    const right = grayToLevel(gray[2 * i + 1]);
    packed[i] = HIGH_NIBBLE_FIRST ? (left << 4) | right : (right << 4) | left;
  }
  return packed;
}
