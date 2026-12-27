// What the categories whose things are Discogs releases share.
import {
  joined,
  options,
  rows,
  texts,
  type FieldSpec,
  type LookupModule,
  type TitleLike,
} from "./contract";

const GRADES = ["M", "NM", "VG+", "VG", "G+", "G", "F", "P"];
/** Goldmine grades, for what plays. */
export const MEDIA = options(GRADES);
/** The same, for what holds it, which may be a plain one. */
export const HOLDER = options([...GRADES, "generic"], { generic: "Generic" });

export const MATRIX: FieldSpec = {
  key: "matrix_runout",
  label: "Matrix / runout",
  kind: "text",
  hint: "What is etched near the label",
};

export const creators = (details: TitleLike["details"]) => texts(details.artists).join(", ");

const release = (details: TitleLike["details"]) =>
  typeof details.discogs_id === "number" ? String(details.discogs_id) : null;

/** The fields of a release, with a category's own about the format among them. */
export const releaseFields = (own: readonly FieldSpec[] = []): FieldSpec[] => [
  { key: "artists", label: "Artists", kind: "list", hint: "One per line" },
  { key: "label", label: "Label", kind: "text" },
  { key: "catalogue_number", label: "Catalogue number", kind: "text" },
  { key: "country", label: "Country", kind: "text" },
  { key: "release_date", label: "Release date", kind: "text", hint: "YYYY, YYYY-MM or YYYY-MM-DD" },
  { key: "format_text", label: "Format", kind: "text" },
  { key: "discs", label: "Discs", kind: "int" },
  ...own,
  { key: "genres", label: "Genres", kind: "list", hint: "One per line" },
  { key: "styles", label: "Styles", kind: "list", hint: "One per line" },
  {
    key: "track_list",
    label: "Track list",
    kind: "rows",
    columns: [
      { key: "position", label: "Position" },
      { key: "title", label: "Track" },
      { key: "duration", label: "Length" },
    ],
  },
  { key: "discogs_id", label: "Discogs ID", kind: "int" },
];

export function TrackList({ title }: { title: TitleLike }) {
  const tracks = rows(title.details.track_list);
  if (tracks.length === 0) return null;
  return (
    <section>
      <h3>Track list</h3>
      <ul className="list">
        {tracks.map((track, index) => (
          <li key={index}>{joined(track.position, track.title, track.duration)}</li>
        ))}
      </ul>
    </section>
  );
}

export const discogs: LookupModule = {
  key: "discogs",
  label: "Discogs",
  credit: "Data provided by Discogs.",
  inputs: [
    { by: "barcode", label: "Barcode" },
    { by: "text", label: "Artist or title" },
    { by: "release_url", label: "Release address" },
  ],
  ref: release,
  page: (details) => {
    const id = release(details);
    return id ? `https://www.discogs.com/release/${id}` : null;
  },
};
