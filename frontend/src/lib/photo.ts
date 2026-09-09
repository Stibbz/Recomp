/* Client-side resize before upload (BUILD_SPEC §6.1).
 *
 * This runs first for two reasons. Safari decodes HEIC natively into a canvas,
 * so drawing and re-encoding sidesteps the format problem entirely on the device
 * that creates it — and it turns a 4MB cellular upload into roughly 250KB.
 *
 * The server re-decodes whatever arrives regardless (a Shortcut or a desktop
 * drag-and-drop can still deliver the original), so this is an optimisation, not
 * a guarantee. When anything here fails, hand the original file over and let the
 * server do the work. */

export const MAX_EDGE = 1600;
export const QUALITY = 0.82;

async function decode(file: File): Promise<ImageBitmap | HTMLImageElement> {
  if (typeof createImageBitmap === "function") {
    // `from-image` applies the EXIF rotation while decoding. Without it a
    // portrait iPhone photo would be re-encoded sideways, and the tag that said
    // so is discarded on the way out.
    return await createImageBitmap(file, { imageOrientation: "from-image" });
  }
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error("could not decode that image"));
      img.src = url;
    });
    return img;
  } finally {
    URL.revokeObjectURL(url);
  }
}

export async function shrink(file: File): Promise<Blob> {
  let source: ImageBitmap | HTMLImageElement;
  try {
    source = await decode(file);
  } catch {
    return file;
  }

  const width = "width" in source ? source.width : 0;
  const height = "height" in source ? source.height : 0;
  if (width === 0 || height === 0) return file;

  const scale = Math.min(1, MAX_EDGE / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);

  const ctx = canvas.getContext("2d");
  if (ctx === null) return file;
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  if ("close" in source) source.close();

  const blob = await new Promise<Blob | null>((resolve) =>
    canvas.toBlob(resolve, "image/jpeg", QUALITY),
  );
  return blob ?? file;
}
