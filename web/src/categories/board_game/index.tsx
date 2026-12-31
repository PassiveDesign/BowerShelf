import {
  joined,
  optionLabel,
  options,
  text,
  texts,
  type CategoryModule,
  PLAYED,
} from "../contract";

const CONDITIONS = options(["new", "very_good", "good", "acceptable", "poor"], {
  new: "New",
  very_good: "Very good",
  good: "Good",
  acceptable: "Acceptable",
  poor: "Poor",
});
const YES_NO = options(["yes", "no"], { yes: "Yes", no: "No" });

const designers = (details: Record<string, unknown>) => texts(details.designers).join(", ");

const game = (details: Record<string, unknown>) =>
  typeof details.bgg_id === "number" ? String(details.bgg_id) : null;

const boardGame: CategoryModule = {
  key: "board_game",
  label: "Board games",
  one: "game",
  nameLabel: "Title",
  stacks: false,
  barcodes: true,
  titleFields: [
    { key: "designers", label: "Designers", kind: "list", hint: "One per line" },
    { key: "publishers", label: "Publishers", kind: "list", hint: "One per line" },
    { key: "min_players", label: "Fewest players", kind: "int" },
    { key: "max_players", label: "Most players", kind: "int" },
    { key: "play_time", label: "Play time (minutes)", kind: "int" },
    { key: "min_age", label: "Minimum age", kind: "int" },
    { key: "edition", label: "Edition", kind: "text" },
    { key: "expansion_of", label: "Expansion of", kind: "text" },
    { key: "bgg_id", label: "BoardGameGeek ID", kind: "int" },
  ],
  copyFields: [
    { key: "condition", label: "Condition", kind: "choice", options: CONDITIONS },
    { key: "complete", label: "Complete", kind: "choice", options: YES_NO },
    { key: "sleeved", label: "Sleeved", kind: "choice", options: YES_NO },
  ],
  creators: designers,
  summary: (title) => joined(designers(title.details), title.year, text(title.details.edition)),
  condition: ({ details }) =>
    joined(
      details.condition ? optionLabel(CONDITIONS, details.condition) : "",
      details.complete === "no" ? "Incomplete" : "",
      details.sleeved === "yes" ? "Sleeved" : "",
    ),
  copyDefaults: {},
  filters: [
    {
      key: "players",
      label: "Players",
      options: Array.from({ length: 10 }, (_, index) => ({
        value: String(index + 1),
        label: index ? `${index + 1} players` : "1 player",
      })),
    },
    {
      key: "time",
      label: "Time available",
      options: [30, 60, 90, 120, 180].map((minutes) => ({
        value: String(minutes),
        label: `Up to ${minutes} minutes`,
      })),
    },
    { key: "designer", label: "Designer" },
    { key: "publisher", label: "Publisher" },
    { key: "condition", label: "Condition", options: CONDITIONS },
    { key: "complete", label: "Complete", options: YES_NO },
    { key: "sleeved", label: "Sleeved", options: YES_NO },
  ],
  picker: {
    filters: ["players", "time"],
    leftOut: (n) => `${n} ${n === 1 ? "expansion matches" : "expansions match"} too. They are never picked.`,
    lacking: "the number of players or the play time",
  },
  plays: PLAYED,
  sorts: [
    { key: "designer", label: "Designer" },
    { key: "play_time", label: "Play time" },
    { key: "players", label: "Most players" },
  ],
  lookups: [
    {
      // The same as the service's key, so that the About page finds the logo.
      key: "bgg",
      label: "BoardGameGeek",
      credit: "Game data from BoardGameGeek.",
      coverCredit: "Cover from BoardGameGeek.",
      inputs: [{ by: "text", label: "Game name" }],
      ref: game,
      page: (details) => {
        const id = game(details);
        return id ? `https://boardgamegeek.com/boardgame/${id}` : null;
      },
      // Their terms ask for it. It is loaded from them, and never kept here.
      badge: {
        src: "https://cf.geekdo-images.com/HZy35cmzmmyV9BarSuk6ug__small/img/gbE7sulIurZE_Tx8EQJXnZSKI6w=/fit-in/200x150/filters:strip_icc()/pic7779581.png",
        alt: "Powered by BGG",
        link: "https://boardgamegeek.com/",
      },
    },
  ],
};

export default boardGame;
