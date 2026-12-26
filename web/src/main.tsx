import { createRoot } from "react-dom/client";

import { setLocal } from "./api/client";
import "./kit/bedrockui.css";
import "./app.css";
import { App } from "./app";
import { local } from "./local/copy";
import { watchTheme } from "./theme";

watchTheme();
setLocal(local);
createRoot(document.getElementById("root")!).render(<App />);
