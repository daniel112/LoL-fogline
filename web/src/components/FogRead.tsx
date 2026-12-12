import { CloudFog } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Fog Reads = fogline's lane-specific macro analyses (what a player does in the fog of war).
 * They share one mark (a fog cloud in the --fl-fog colour) so they read as a set wherever they appear.
 */

/** Small "Fog Read" tag for a page's eyebrow line. */
export function FogReadTag({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-[5px] border border-fog/40 bg-fog/10 px-1.5 py-px text-fog normal-case", className)}>
      <CloudFog className="size-3.5" aria-hidden />
      Fog Read
    </span>
  );
}

/** The Fog Read icon on its own (headings, card thumbnails). */
export function FogIcon({ className }: { className?: string }) {
  return <CloudFog className={cn("text-fog", className)} aria-hidden />;
}
