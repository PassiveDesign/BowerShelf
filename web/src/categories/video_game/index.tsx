import {
  joined,
  optionLabel,
  options,
  text,
  type CategoryModule,
  PLAYED,
} from "../contract";

const COMPLETENESS = options(["loose", "boxed", "complete", "sealed"], {
  loose: "Loose",
  boxed: "Boxed",
  complete: "Complete",
  sealed: "Sealed",
});
const CONDITIONS = options(["new", "very_good", "good", "acceptable", "poor"], {
  new: "New",
  very_good: "Very good",
  good: "Good",
  acceptable: "Acceptable",
  poor: "Poor",
});

const SHOPS = options(["steam", "gog", "epic", "xbox", "playstation", "nintendo", "other"], {
  steam: "Steam",
  gog: "GOG",
  epic: "Epic",
  xbox: "Xbox",
  playstation: "PlayStation",
  nintendo: "Nintendo",
  other: "Another shop",
});

// With the platform, so that a refresh gives that platform's date.
const release = ({ igdb_id, platform }: Record<string, unknown>) => {
  if (typeof igdb_id !== "number") return null;
  return typeof platform === "string" && platform
    ? `${igdb_id}:${platform.slice(0, 100)}`
    : String(igdb_id);
};

const videoGame: CategoryModule = {
  key: "video_game",
  label: "Video games",
  one: "game",
  nameLabel: "Title",
  stacks: false,
  barcodes: true,
  titleFields: [
    { key: "platform", label: "Platform", kind: "text" },
    { key: "region", label: "Region", kind: "text" },
    { key: "developer", label: "Developer", kind: "text" },
    { key: "publisher", label: "Publisher", kind: "text" },
    {
      key: "release_date",
      label: "Release date",
      kind: "text",
      hint: "YYYY, YYYY-MM or YYYY-MM-DD",
    },
    { key: "genres", label: "Genres", kind: "list", hint: "One per line" },
    { key: "igdb_id", label: "IGDB ID", kind: "int" },
    { key: "steam_id", label: "Steam ID", kind: "int" },
  ],
  copyFields: [
    { key: "digital", label: "Digital from", kind: "choice", options: SHOPS },
    { key: "completeness", label: "Completeness", kind: "choice", options: COMPLETENESS },
    { key: "condition", label: "Condition", kind: "choice", options: CONDITIONS },
  ],
  creators: (details) => text(details.developer),
  summary: (title) => joined(title.details.platform, title.year, title.details.region),
  condition: ({ details }) =>
    joined(
      details.completeness ? optionLabel(COMPLETENESS, details.completeness) : "",
      details.condition ? optionLabel(CONDITIONS, details.condition) : "",
    ),
  copyDefaults: {},
  unmatched: (details) => !!details?.steam_id && !details.igdb_id,
  hides: (details) => (details.digital ? ["completeness", "condition", "location_id"] : []),
  where: ({ details }) =>
    details?.digital ? `Digital, from ${optionLabel(SHOPS, details.digital)}` : "",
  filters: [
    { key: "platform", label: "Platform" },
    { key: "region", label: "Region" },
    { key: "genre", label: "Genre" },
    { key: "developer", label: "Developer" },
    { key: "completeness", label: "Completeness", options: COMPLETENESS },
    { key: "condition", label: "Condition", options: CONDITIONS },
    { key: "digital", label: "Digital from", options: SHOPS },
  ],
  picker: { filters: ["platform", "genre"] },
  plays: PLAYED,
  statuses: [
    { key: "backlog", label: "Backlog", meaning: "Not played yet", unplayed: true },
    { key: "active", label: "Active", meaning: "Playing now", unplayed: false },
    { key: "shelved", label: "Shelved", meaning: "Paused, means to return", unplayed: false },
    { key: "finished", label: "Finished", meaning: "Reached the end, or done with it", unplayed: false },
    { key: "abandoned", label: "Abandoned", meaning: "Stopped, not going back", unplayed: false },
  ],
  sorts: [
    { key: "platform", label: "Platform" },
    { key: "developer", label: "Developer" },
  ],
  lookups: [
    {
      key: "igdb",
      label: "IGDB",
      credit: "Game data from IGDB.com.",
      inputs: [{ by: "text", label: "Game name" }],
      ref: release,
      // The address of one game needs a name that is not stored.
      page: (details) => (release(details) ? "https://www.igdb.com/" : null),
    },
  ],
};

export default videoGame;
