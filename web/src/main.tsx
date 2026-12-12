import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { ChampionIconsProvider } from "@/components/ChampionIcon";
import { TooltipProvider } from "@/components/ui/tooltip";
import { App } from "./App";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <TooltipProvider delayDuration={300}>
        <ChampionIconsProvider>
          <App />
        </ChampionIconsProvider>
      </TooltipProvider>
    </BrowserRouter>
  </StrictMode>,
);
