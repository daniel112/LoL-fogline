import type { Role } from "@/data/types";

/** Riot's position icons (Community Dragon), for role badges. */
const CDRAGON =
  "https://raw.communitydragon.org/latest/plugins/rcp-fe-lol-static-assets/global/default/svg";
export const ROLE_ICON: Record<Role, string> = {
  top: `${CDRAGON}/position-top.svg`,
  jungle: `${CDRAGON}/position-jungle.svg`,
  mid: `${CDRAGON}/position-middle.svg`,
  bot: `${CDRAGON}/position-bottom.svg`,
  support: `${CDRAGON}/position-utility.svg`,
};
