import { PLAYED, joined, text, type CategoryModule } from "../contract";
import {
  creators,
  discogs,
  HOLDER,
  MATRIX,
  MEDIA,
  releaseFields,
  TrackList,
} from "../releases";

const vinyl: CategoryModule = {
  key: "vinyl",
  label: "Vinyl",
  one: "record",
  nameLabel: "Title",
  stacks: false,
  barcodes: true,
  titleFields: releaseFields([
    { key: "size", label: "Size", kind: "text" },
    { key: "speed", label: "Speed", kind: "text" },
    { key: "colour", label: "Colour", kind: "text" },
  ]),
  copyFields: [
    { key: "media_condition", label: "Media condition", kind: "choice", options: MEDIA },
    { key: "sleeve_condition", label: "Sleeve condition", kind: "choice", options: HOLDER },
    MATRIX,
  ],
  etched: MATRIX.key,
  copyFacts: ({ details }) =>
    details.matrix_runout ? [[MATRIX.label, text(details.matrix_runout)]] : [],
  creators,
  summary: (title) => joined(creators(title.details), title.year, title.details.format_text),
  condition: ({ details }) =>
    joined(
      details.media_condition ? `Media ${text(details.media_condition)}` : "",
      details.sleeve_condition ? `Sleeve ${text(details.sleeve_condition)}` : "",
    ),
  copyDefaults: {},
  filters: [
    { key: "genre", label: "Genre" },
    { key: "style", label: "Style" },
    { key: "label", label: "Label" },
    { key: "media_condition", label: "Media condition", options: MEDIA },
    { key: "sleeve_condition", label: "Sleeve condition", options: HOLDER },
  ],
  picker: { filters: ["genre", "style"] },
  plays: PLAYED,
  sorts: [
    { key: "artist", label: "Artist" },
    { key: "label", label: "Label" },
  ],
  Detail: TrackList,
  lookups: [discogs],
};

export default vinyl;
