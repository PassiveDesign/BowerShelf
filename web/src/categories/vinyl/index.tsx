import {
  joined,
  options,
  rows,
  text,
  texts,
  type CategoryModule,
  type TitleLike,
} from "../contract";

const GRADES = ["M", "NM", "VG+", "VG", "G+", "G", "F", "P"];
const MEDIA = options(GRADES);
const SLEEVE = options([...GRADES, "generic"], { generic: "Generic" });

const creators = (details: TitleLike["details"]) => texts(details.artists).join(", ");

const release = (details: TitleLike["details"]) =>
  typeof details.discogs_id === "number" ? String(details.discogs_id) : null;

function TrackList({ title }: { title: TitleLike }) {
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

const vinyl: CategoryModule = {
  key: "vinyl",
  label: "Vinyl",
  one: "record",
  nameLabel: "Title",
  stacks: false,
  barcodes: true,
  titleFields: [
    { key: "artists", label: "Artists", kind: "list", hint: "One per line" },
    { key: "label", label: "Label", kind: "text" },
    { key: "catalogue_number", label: "Catalogue number", kind: "text" },
    { key: "country", label: "Country", kind: "text" },
    {
      key: "release_date",
      label: "Release date",
      kind: "text",
      hint: "YYYY, YYYY-MM or YYYY-MM-DD",
    },
    { key: "format_text", label: "Format", kind: "text" },
    { key: "discs", label: "Discs", kind: "int" },
    { key: "size", label: "Size", kind: "text" },
    { key: "speed", label: "Speed", kind: "text" },
    { key: "colour", label: "Colour", kind: "text" },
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
  ],
  copyFields: [
    { key: "media_condition", label: "Media condition", kind: "choice", options: MEDIA },
    { key: "sleeve_condition", label: "Sleeve condition", kind: "choice", options: SLEEVE },
  ],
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
    { key: "sleeve_condition", label: "Sleeve condition", options: SLEEVE },
  ],
  sorts: [
    { key: "artist", label: "Artist" },
    { key: "label", label: "Label" },
  ],
  Detail: TrackList,
  lookups: [
    {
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
    },
  ],
};

export default vinyl;
