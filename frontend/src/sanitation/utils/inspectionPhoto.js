import { API_BASE_URL } from "../../shared/apiClient";

/** The same limits as the server (backend/api/services/upload.py), which checks again. */
export const MAX_INSPECTION_PHOTO_BYTES = 5 * 1024 * 1024;
const TYPES = ["image/jpeg", "image/pjpeg", "image/png", "image/x-png", "image/webp", "image/heic", "image/heif"];
const EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"];
export const INSPECTION_PHOTO_ACCEPT = ["image/jpeg", "image/png", "image/webp", "image/heic", "image/heif", ...EXTENSIONS].join(",");

/** Why this file cannot be attached, or "". */
export function inspectionPhotoProblem(file) {
  const extension = (/\.[^.]+$/.exec(file.name || "")?.[0] || "").toLowerCase();
  // Browsers often give HEIC files no type, or a generic one.
  const type = file.type === "application/octet-stream" ? "" : file.type;
  const known = extension ? EXTENSIONS.includes(extension) : TYPES.includes(type);
  if (!known || (type && !TYPES.includes(type))) return "Only JPG, PNG, WebP and HEIC images are allowed.";
  if (!file.size) return "That file is empty.";
  if (file.size > MAX_INSPECTION_PHOTO_BYTES) return "File size exceeds 5MB limit.";
  return "";
}

/**
 * The address to show a stored photo from, or "" when the value is not one. A whole storage
 * address is used as it is; a server path ("/media/...", local file storage) belongs to the API's
 * host, not to the page's.
 */
export function inspectionPhotoUrl(value) {
  const stored = String(value || "").trim();
  if (/^https?:\/\//i.test(stored)) return stored;
  if (!stored.startsWith("/") || stored.startsWith("//")) return "";
  return new URL(stored, new URL(API_BASE_URL, window.location.origin)).href;
}
