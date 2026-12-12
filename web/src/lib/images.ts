/**
 * Logos and player photos are loaded straight from Leaguepedia's image host (static.wikia.nocookie.net).
 * That host answers requests carrying another site's referrer with a 300×171 "image unavailable" placeholder,
 * and browsers cache that placeholder under the image's URL. So:
 *  - images are requested with no referrer (here and in index.html),
 *  - the URL gets a version param, so a placeholder cached earlier isn't reused (bump it if that happens again),
 *  - a placeholder that still arrives is detected and replaced by the badge/initials fallback.
 */
const WIKI_HOST = "static.wikia.nocookie.net";
const CACHE_VERSION = "fl2";

export function remoteImageSrc(url: string): string {
  if (!url.includes(WIKI_HOST)) return url;
  return `${url}${url.includes("?") ? "&" : "?"}${CACHE_VERSION}`;
}

/** True when the loaded image is the host's "unavailable" placeholder rather than the real picture. */
export function isPlaceholder(img: HTMLImageElement): boolean {
  return img.src.includes(WIKI_HOST) && img.naturalWidth === 300 && img.naturalHeight === 171;
}
