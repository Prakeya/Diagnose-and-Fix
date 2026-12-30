import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/index.css";
import { installPointerEffects } from "./utils/pointerEffects";
import { ThemeProvider } from "./context/ThemeContext";
import App from "./App";

installPointerEffects();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </StrictMode>,
);
