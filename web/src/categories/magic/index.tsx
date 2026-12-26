import {
  joined,
  optionLabel,
  options,
  rows,
  text,
  type CategoryModule,
  type TitleLike,
} from "../contract";

const COLOURS = options(["W", "U", "B", "R", "G"], {
  W: "White",
  U: "Blue",
  B: "Black",
  R: "Red",
  G: "Green",
});
const FINISHES = options(["nonfoil", "foil", "etched"], {
  nonfoil: "Nonfoil",
  foil: "Foil",
  etched: "Etched",
});
const CONDITIONS = options(["M", "NM", "LP", "MP", "HP", "DMG"], {
  M: "Mint (M)",
  NM: "Near mint (NM)",
  LP: "Lightly played (LP)",
  MP: "Moderately played (MP)",
  HP: "Heavily played (HP)",
  DMG: "Damaged (DMG)",
});

function Faces({ title }: { title: TitleLike }) {
  const faces = rows(title.details.faces);
  if (faces.length === 0) return null;
  return (
    <section>
      <h3>Faces</h3>
      <ul className="list">
        {faces.map((face, index) => (
          <li key={index}>{joined(face.name, face.mana_cost, face.type_line)}</li>
        ))}
      </ul>
    </section>
  );
}

const magic: CategoryModule = {
  key: "magic",
  label: "Magic cards",
  one: "card",
  nameLabel: "Card name",
  stacks: true,
  barcodes: false,
  titleFields: [
    { key: "set_code", label: "Set code", kind: "text", required: true },
    { key: "set_name", label: "Set name", kind: "text" },
    { key: "collector_number", label: "Collector number", kind: "text", required: true },
    { key: "rarity", label: "Rarity", kind: "text" },
    { key: "mana_cost", label: "Mana cost", kind: "text" },
    { key: "type_line", label: "Type", kind: "text" },
    { key: "colours", label: "Colours", kind: "choices", options: COLOURS },
    {
      key: "faces",
      label: "Faces",
      kind: "rows",
      columns: [
        { key: "name", label: "Face name" },
        { key: "mana_cost", label: "Face mana cost" },
        { key: "type_line", label: "Face type" },
      ],
    },
    { key: "scryfall_id", label: "Scryfall ID", kind: "text" },
  ],
  copyFields: [
    { key: "finish", label: "Finish", kind: "choice", required: true, options: FINISHES },
    { key: "language", label: "Language", kind: "text" },
    { key: "condition", label: "Condition", kind: "choice", options: CONDITIONS },
  ],
  creators: () => "",
  summary: ({ details }) =>
    joined(text(details.set_code).toUpperCase(), details.collector_number, details.rarity),
  condition: ({ details }) =>
    joined(optionLabel(FINISHES, details.finish), details.language, details.condition),
  copyDefaults: { finish: "nonfoil", language: "en" },
  filters: [
    { key: "set", label: "Set" },
    { key: "rarity", label: "Rarity" },
    { key: "colour", label: "Colour", options: COLOURS },
    { key: "finish", label: "Finish", options: FINISHES },
    { key: "language", label: "Language" },
    { key: "condition", label: "Condition", options: CONDITIONS },
  ],
  sorts: [
    { key: "set", label: "Set" },
    { key: "collector_number", label: "Collector number" },
  ],
  Detail: Faces,
  lookups: [
    {
      key: "scryfall",
      label: "Scryfall",
      credit: "Card data and images from Scryfall.",
      inputs: [
        { by: "text", label: "Card name" },
        { by: "set_number", label: "Set and number", hint: "isd 51" },
      ],
      ref: (details) => text(details.scryfall_id) || null,
      page: (details) => {
        const set = text(details.set_code);
        const number = text(details.collector_number);
        if (!set || !number) return null;
        return `https://scryfall.com/card/${encodeURIComponent(set)}/${encodeURIComponent(number)}`;
      },
    },
  ],
};

export default magic;
