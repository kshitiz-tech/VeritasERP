import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { setTheme } from "@ui5/webcomponents-base/dist/config/Theme.js";
import "@ui5/webcomponents/dist/Assets.js";
import "@ui5/webcomponents-fiori/dist/Assets.js";
import "@ui5/webcomponents-icons/dist/AllIcons.js";
import { ThemeProvider } from "@ui5/webcomponents-react";
import App from "./App";
import "./index.css";

void setTheme("sap_horizon");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </StrictMode>,
);
