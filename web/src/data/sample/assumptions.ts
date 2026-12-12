import type { Assumption } from "../types";

/** Mirrors pipeline/fogline/profile.py ASSUMPTIONS so sample screens show the same ids and wording. */
export const SAMPLE_ASSUMPTIONS: Assumption[] = [
  { id: "A1", name: "Roles", text: "GRID's role field is empty, so roles come from items (2026) or CS and positions (2025)." },
  { id: "A2", name: "Camp clears", text: "A camp counts as cleared when the jungler is at its centre and gains the camp's gold, or stays at least 8 s." },
  { id: "A3", name: "First clear", text: "Camps from 0:40 until the first gank, a repeated camp, or 5:30. Full clear = 5+ camps without a gank; invade = an enemy camp in it." },
  { id: "A4", name: "Ganks", text: "Jungler on a lane within 1800 units of an enemy laner between 2:30 and 15:00. How many detected ganks are real can't be measured." },
  { id: "A5", name: "Recalls", text: "First back = first time in base after 1:30 that isn't a respawn." },
  { id: "A6", name: "Control wards", text: "A Control Ward leaving the jungler's inventory outside the fountain is placed where the jungler stands." },
  { id: "A7", name: "Map areas", text: "Camp centres, lanes and river are approximate Summoner's Rift geometry." },
  { id: "A8", name: "Baseline", text: "'Opponents' are the other junglers in the same games, not a league-wide average." },
  { id: "S1", name: "Side patterns", text: "A pattern explains part of a side gap when it happens more on that side and comes with a higher win rate. This shows correlation, not cause." },
];
