// Phone photos are ~4000 px and several MB. The backend only reads receipts at up to 2000 px
// (backend/app/services/ocr_service.py MAX_SIDE), so shrink before upload: faster on mobile data,
// and a smaller photo to store.
const MAX_SIDE = 2000;

/** A JPEG no larger than MAX_SIDE on its long side, or the original file if it's already small
 *  or the browser can't decode it (e.g. HEIC outside Safari). Never throws. */
export async function shrinkImage(file: File): Promise<File> {
  try {
    const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = MAX_SIDE / Math.max(bitmap.width, bitmap.height);
    if (scale >= 1) {
      bitmap.close();
      return file;
    }
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
    if (!blob || blob.size >= file.size) return file;
    const name = file.name.replace(/\.[^.]*$/, "") + ".jpg";
    return new File([blob], name, { type: "image/jpeg" });
  } catch {
    return file;
  }
}
