// The web half of the server's invented category, used only to prove the contract.
import { joined, type CategoryModule } from "../contract";

const stamps: CategoryModule = {
  key: "stamps",
  label: "Stamps",
  one: "stamp",
  nameLabel: "Name",
  stacks: true,
  barcodes: true,
  titleFields: [
    { key: "country", label: "Country", kind: "text", required: true },
    { key: "face_value", label: "Face value", kind: "text" },
  ],
  copyFields: [{ key: "mint", label: "Mint", kind: "text" }],
  creators: () => "",
  summary: ({ details }) => joined(details.country, details.face_value),
  condition: ({ details }) => joined(details.mint),
  copyDefaults: {},
  filters: [{ key: "country", label: "Country" }],
  sorts: [{ key: "face_value", label: "Face value" }],
};

export default stamps;
