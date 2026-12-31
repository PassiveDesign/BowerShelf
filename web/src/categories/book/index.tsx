import { joined, optionLabel, options, text, texts, type CategoryModule } from "../contract";

const CONDITIONS = options(["new", "fine", "very_good", "good", "fair", "poor"], {
  new: "New",
  fine: "Fine",
  very_good: "Very good",
  good: "Good",
  fair: "Fair",
  poor: "Poor",
});
const SIGNED = options(["yes", "no"], { yes: "Yes", no: "No" });

const authors = (details: Record<string, unknown>) => texts(details.authors).join(", ");

const book: CategoryModule = {
  key: "book",
  label: "Books",
  one: "book",
  nameLabel: "Title",
  stacks: false,
  barcodes: true,
  titleFields: [
    { key: "authors", label: "Authors", kind: "list", hint: "One per line" },
    { key: "publisher", label: "Publisher", kind: "text" },
    { key: "format", label: "Format", kind: "text" },
    { key: "language", label: "Language", kind: "text" },
    { key: "series", label: "Series", kind: "text" },
    { key: "series_number", label: "Number in series", kind: "text" },
    { key: "isbn", label: "ISBN", kind: "text" },
    { key: "pages", label: "Pages", kind: "int" },
    {
      key: "publish_date",
      label: "Publish date",
      kind: "text",
      hint: "YYYY, YYYY-MM or YYYY-MM-DD",
    },
    { key: "open_library_id", label: "Open Library ID", kind: "text" },
  ],
  copyFields: [
    { key: "condition", label: "Condition", kind: "choice", options: CONDITIONS },
    { key: "signed", label: "Signed", kind: "choice", options: SIGNED },
  ],
  creators: authors,
  summary: (title) => joined(authors(title.details), title.year, title.details.format),
  condition: ({ details }) =>
    joined(
      details.condition ? optionLabel(CONDITIONS, details.condition) : "",
      details.signed === "yes" ? "Signed" : "",
    ),
  copyDefaults: {},
  filters: [
    { key: "author", label: "Author" },
    { key: "publisher", label: "Publisher" },
    { key: "language", label: "Language" },
    { key: "format", label: "Format" },
    { key: "series", label: "Series" },
    { key: "condition", label: "Condition", options: CONDITIONS },
    { key: "signed", label: "Signed", options: SIGNED },
  ],
  picker: { filters: ["author", "format", "series"] },
  plays: { button: "Finished reading", last: "Last read", times: ["read", "reads"] },
  sorts: [
    { key: "author", label: "Author" },
    { key: "series", label: "Series" },
    { key: "publisher", label: "Publisher" },
  ],
  lookups: [
    {
      key: "openlibrary",
      label: "Open Library",
      credit: "Book data from Open Library.",
      coverCredit: "Cover from Open Library.",
      inputs: [
        { by: "isbn", label: "ISBN" },
        { by: "text", label: "Title or author" },
      ],
      ref: (details) => text(details.open_library_id) || null,
      page: (details) => {
        const id = text(details.open_library_id);
        return id ? `https://openlibrary.org/books/${encodeURIComponent(id)}` : null;
      },
    },
  ],
};

export default book;
