# TODO

Open work for fogline, written so a new Claude session can pick it up or get its bearings. Read this, then
[CLAUDE.md](CLAUDE.md) (rules: never commit GRID data, every number is **event** or **derived**) and the
[README](README.md) (commands, data sources). Method write-ups are in [docs/](docs/).

Pipeline commands run from `pipeline/` as `python3.14 -m fogline.cli <command>`. Everything they write goes to
`generated/` or `web/public/data/`, both git-ignored. Run `sh scripts/check-no-data.sh` before any commit.

## 1. Teamfight analysis (next major feature)

**Status:** v1 built 2026-12-09, every team since 2026-12-10: `fogline teamfights` (ult uses A27, fights A26, advantage inputs A28;
in `fogline all`) and the Teamfights page, linked from the team page. Spec and results:
[docs/teamfights.md](docs/teamfights.md).

**Next steps:**
- **Fight style (A29):** champion fight roles measured from how each champion's ult is used (engage share, distance to
  the enemy at the first kill, long-range / travel), draft-expected style per team, observed style per fight; show both
  in the fight detail (the "Fight style" tile says "coming next").
- **Team categories:** per variable (synergy & roles, positioning & targeting, numbers / vision / cooldowns) a
  clearly above / about / clearly below label vs the league; first-enemy-killed role, ult coordination (2+ ults within
  3 s), team spread before the first kill.
- ~~More teams~~: done 2026-12-10, all 44 teams (shared per-game files, ~300 MB). A ranking page across teams is
  not built yet.
- Ult cooldown estimate is weak on its own (A28); test a level-based cooldown before leaning on "ults up".

**Done when (v2):** every scouted team has a Teamfights page with style and category labels, each with its sample.

## 2. Remaining jungle and mid analysis

- **Jungle: after the first clear.** Only the first clear and ganks are covered; where the jungler goes from ~4 to 10
  minutes (second clear, invades, objectives) isn't.
- **Mid: priority after laning.** Only the *first* drake, grubs and herald are measured (A12).

## 3. Local LLM chat helper: ask questions about the current page

**Goal:** a chat panel in the web app where a coach can ask about what's on screen ("why is this marked notable?",
"what does A11 mean?", "how does Loki's roaming compare with the league?") and get answers grounded in the page's
data.

**Where the model runs:** raw GRID data never leaves the machine, but analysed output can (the hosted app already
serves it; CLAUDE.md). So the model may see the page's analysed JSON, never raw feeds or `fogline.sqlite`. That allows
a hosted LLM API as well as a local model (Ollama or llama.cpp on `localhost`, or an in-browser model like WebLLM).

**Sketch:**
- Context per question: the JSON the current page already loaded (team / player / game files from
  `web/public/data/`), plus the assumption texts (A1–A13, `profile.ASSUMPTIONS`) and the relevant method doc
  (`docs/*-analyzer.md`). Keep it small: send the page's numbers, not whole game paths.
- A thin local endpoint (Python stdlib `http.server` in `pipeline/`, or a Vite dev proxy) that forwards to the local
  model; the web app talks only to `localhost`.
- UI (web side): a side panel on each page, showing which data the answer used.

**Rules the answers must follow** (put them in the system prompt and check them):
- Only use numbers from the provided page data; say "not in this data" otherwise. Never invent stats.
- Keep **event** vs **derived** labels and assumption ids; never call derived values verified.
- Keep intervals and sample sizes when quoting a rate; "notable" only where the data says so.
- Association, not cause (side gaps, matchup effects).

**Decide first:** which local model (size vs laptop speed), runtime (Ollama vs in-browser), and whether it must work
fully offline for demos.

**Done when:** from a player page, asking a question returns an answer that quotes the page's numbers with their
labels, and only the page's analysed data is sent to the model (check the browser's network tab).

## Known limits to keep in mind

- **Gank detection precision can't be measured** from the feed (assumption A4); no VOD review is planned. Never
  describe derived values as verified.
- **Sample per team:** the database now holds every LoL game (`extract --all`, 1,741 games; 38 teams with ≥ 20), so
  other teams' profiles use their full schedule, not just games against Cloud9 Kia. The team `profile` and `sides`
  baselines are still "opponents in the same games"; say so when showing another team.
- **Side analysis is association, not cause**; opponent strength isn't controlled.
- **Solo queue isn't pro play:** always its own section, never mixed into pro numbers.
- **Raw GRID data stays local:** feeds and `fogline.sqlite` never leave the machine; analysed output (the web export)
  may, and the hosted app serves it.
