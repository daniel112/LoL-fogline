import type { ReactNode } from "react";
import type { TeamSummary } from "@/data/types";
import { cn } from "@/lib/utils";

/** Dark or light text, whichever reads on this background. */
export function inkOn(hex: string): string {
  const n = parseInt(hex.replace("#", ""), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const v = c / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b! > 0.45 ? "#0b0d10" : "#ffffff";
}
const lum = (hex: string) => {
  const n = parseInt(hex.replace("#", ""), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const v = c / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
};

/** A brand colour that stands out on the dark page: dark ones (black, navy) are mixed with white until they read
 * at about 3:1 against the background. For fills, markers and text; banners keep the real colour. */
export function onDark(hex: string): string {
  if (!/^#[0-9a-f]{6}$/i.test(hex)) return hex;
  const n = parseInt(hex.slice(1), 16);
  const rgb = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  for (let k = 0; k <= 1.0001; k += 0.05) {
    const c = rgb.map((v) => Math.round(v + (255 - v) * k));
    const out = "#" + c.map((v) => v.toString(16).padStart(2, "0")).join("");
    if (lum(out) >= 0.17) return out;
  }
  return "#ffffff";
}

/** colour = the brand colour made readable on the dark page (accents, fills, markers, text); banner = the real brand
 * colour, for surfaces filled with it (banners, the sticky bar), with inkOn(banner) for text on them. */
export const brandOf = (t: TeamSummary) => ({
  colour: onDark(t.brand?.color ?? t.color),
  banner: t.brand?.color ?? t.color,
  logoUrl: t.brand?.logoUrl ?? t.logoUrl,
  filter: LOGO_FILTER[t.brand?.logo ?? "original"],
});

export const LOGO_FILTER = { white: "brightness(0) invert(1)", black: "brightness(0)", original: "none" } as const;

/** The team's banner: its brand colour with the official logo on it (white, black or as-is), plus a soft sheen. */
export function TeamBanner({ team, height, logo = 0.55, className, children }: { team: TeamSummary; height: number | string; logo?: number; className?: string; children?: ReactNode }) {
  const b = team.brand;
  const colour = b?.color ?? team.color;
  const url = b?.logoUrl ?? team.logoUrl;
  return (
    <div className={cn("relative isolate overflow-hidden", className)} style={{ height, background: colour }}>
      <div
        aria-hidden
        className="absolute inset-0 -z-10"
        style={{
          background:
            "linear-gradient(115deg, rgba(255,255,255,.16) 0%, rgba(255,255,255,0) 38%), radial-gradient(ellipse at 85% 120%, rgba(0,0,0,.22), transparent 60%)",
        }}
      />
      {url ? (
        <img
          src={url}
          alt=""
          className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 object-contain"
          style={{ height: `${logo * 100}%`, maxWidth: "70%", filter: LOGO_FILTER[b?.logo ?? "original"] }}
        />
      ) : (
        <span className="absolute inset-0 flex items-center justify-center font-heading text-3xl font-bold text-white">{team.tag}</span>
      )}
      {children}
    </div>
  );
}

