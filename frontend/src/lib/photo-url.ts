import type { Photo } from "../api/types";

/** Replacing a photo keeps its id, and the browser may hold the old one for a
 *  day. The time it was taken in makes a new photo a new address. */
export const photoUrl = (photo: Photo) =>
  `/api/photos/${photo.id}?v=${encodeURIComponent(photo.created_at)}`;
