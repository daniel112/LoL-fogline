import { useState } from "react";
import type { Role, TeamSummary } from "@/data/types";
import { isPlaceholder, remoteImageSrc } from "@/lib/images";
import { ROLE_BG } from "@/lib/labels";
import { initials } from "@/lib/stats";
import { cn } from "@/lib/utils";

/** Loads a remote image; reports failure (error or the host's placeholder) so the caller can fall back. */
function RemoteImg({ src, alt, className, onFail }: { src: string; alt: string; className?: string; onFail: () => void }) {
  return (
    <img
      src={remoteImageSrc(src)}
      alt={alt}
      referrerPolicy="no-referrer"
      loading="lazy"
      className={className}
      onError={onFail}
      onLoad={(e) => isPlaceholder(e.currentTarget) && onFail()}
    />
  );
}

const TEAM_SIZE = { sm: "size-[34px] rounded-lg text-xs", md: "size-[52px] rounded-xl text-base", lg: "size-[72px] rounded-2xl text-[22px]" };

/** Team logo, or the tag on the team colour when there's no logo (or it can't load). */
export function TeamBadge({ team, size = "md", className }: { team: Pick<TeamSummary, "tag" | "color" | "logoUrl" | "name">; size?: keyof typeof TEAM_SIZE; className?: string }) {
  const [failed, setFailed] = useState(false);
  if (team.logoUrl && !failed)
    return (
      <div className={cn(TEAM_SIZE[size], "relative shrink-0 bg-logo-tile", className)}>
        <RemoteImg src={team.logoUrl} alt={`${team.name} logo`} className="absolute inset-[12%] h-[76%] w-[76%] object-contain" onFail={() => setFailed(true)} />
      </div>
    );
  return (
    <div
      aria-hidden
      className={cn(TEAM_SIZE[size], "flex shrink-0 items-center justify-center font-heading font-bold text-white", className)}
      style={{ background: team.color }}
    >
      {team.tag}
    </div>
  );
}

const PLAYER_SIZE = { sm: "size-10 text-sm", md: "size-14 text-lg", lg: "size-[76px] text-2xl" };

/** Player photo, or initials on the role colour when there's no photo (or it can't load). */
export function PlayerAvatar({ handle, role, imageUrl, size = "md", className }: { handle: string; role: Role; imageUrl?: string; size?: keyof typeof PLAYER_SIZE; className?: string }) {
  const [failed, setFailed] = useState(false);
  const base = cn(PLAYER_SIZE[size], "shrink-0 rounded-full border-2 border-line-strong", className);
  if (imageUrl && !failed) return <RemoteImg src={imageUrl} alt="" className={cn(base, "object-cover")} onFail={() => setFailed(true)} />;
  return (
    <div aria-hidden className={cn(base, ROLE_BG[role], "flex items-center justify-center font-heading font-bold text-white")}>
      {initials(handle)}
    </div>
  );
}

export function RolePill({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <span className={cn("self-start rounded-md bg-raised px-2 py-0.5 text-[11px] font-semibold tracking-[0.08em] text-soft uppercase", className)}>
      {children}
    </span>
  );
}
