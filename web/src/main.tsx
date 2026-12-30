import { createRoot } from "react-dom/client";

import { setLocal } from "./api/client";
import "./kit/bedrockui.css";
import "./app.css";
import { App } from "./app";
import { local } from "./local/copy";
import { watchTheme } from "./theme";
import { registerWorker } from "./worker";

watchTheme();
// A browser leaves a control that is only partly in sight where it is, which in the recent row
// or at the foot of a form can hide most of it. Tab brings it wholly in. A tap moves nothing.
document.addEventListener("keyup", (event) => {
  const reached = document.activeElement;
  if (event.key === "Tab" && reached !== document.body) {
    reached?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
});
setLocal(local);
registerWorker();
createRoot(document.getElementById("root")!).render(<App />);
