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

const cd: CategoryModule = {
  key: "cd",
  label: "CDs",
  one: "CD",
  nameLabel: "Title",
  stacks: false,
  barcodes: true,
  titleFields: releaseFields(),
  copyFields: [
    { key: "media_condition", label: "Media condition", kind: "choice", options: MEDIA },
    { key: "case_condition", label: "Case condition", kind: "choice", options: HOLDER },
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
      details.case_condition ? `Case ${text(details.case_condition)}` : "",
    ),
  copyDefaults: {},
  filters: [
    { key: "genre", label: "Genre" },
    { key: "style", label: "Style" },
    { key: "label", label: "Label" },
    { key: "media_condition", label: "Media condition", options: MEDIA },
    { key: "case_condition", label: "Case condition", options: HOLDER },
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

export default cd;
