import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles/fonts.css";
import "./styles/tokens.css";
import "./styles/app.css";
import "./styles/editorial.css";

/**
 * Entry point. Order matters: fonts first (so `@font-face` is known before any paint), then
 * tokens (the custom properties every rule reads), then the stylesheet that consumes them.
 */
const container = document.getElementById("root");
if (!container) throw new Error("#root missing from index.html");

createRoot(container).render(<App />);
