import { createRoot } from "react-dom/client";

import { setLocal } from "./api/client";
import "./kit/bedrockui.css";
import "./app.css";
import { App } from "./app";
import { local } from "./local/copy";
import { watchTheme } from "./theme";
import { registerWorker } from "./worker";

watchTheme();
setLocal(local);
registerWorker();
createRoot(document.getElementById("root")!).render(<App />);
