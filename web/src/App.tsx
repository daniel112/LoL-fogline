import { Route, Routes } from "react-router";
import { AppShell, Page } from "@/components/AppShell";
import { FirstClearPage } from "@/features/jungle/FirstClearPage";
import { MidRoamsPage } from "@/features/mid/MidRoamsPage";
import { MidPriorityPage } from "@/features/mid/MidPriorityPage";
import { BotDragonsPage, BotFirstBackPage, BotLanePage } from "@/features/bot/BotPages";
import { TopLanePage, TopSideLanePage, TopTeleportPage } from "@/features/top/TopPages";
import { SupportFightsPage, SupportRoamsPage, SupportVisionPage } from "@/features/support/SupportPages";
import { ControlWardsPage } from "@/features/wards/ControlWardsPage";
import { ObjectiveSetupPage } from "@/features/objectives/ObjectiveSetupPage";
import { DuoPage } from "@/features/duo/DuoPage";
import { ScoutPage } from "@/features/scout/ScoutPage";
import { TeamfightsPage } from "@/features/teamfights/TeamfightsPage";
import { TeamPickerPage } from "@/features/teams/TeamPickerPage";

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<TeamPickerPage />} />
        <Route path="teams/:teamId" element={<ScoutPage />} />
        <Route path="teams/:teamId/teamfights" element={<TeamfightsPage />} />
        <Route path="teams/:teamId/players/:playerId/jungle/first-clear" element={<FirstClearPage />} />
        <Route path="teams/:teamId/players/:playerId/jungle/objectives" element={<ObjectiveSetupPage />} />
        <Route path="teams/:teamId/players/:playerId/mid/roams" element={<MidRoamsPage />} />
        <Route path="teams/:teamId/players/:playerId/mid/priority" element={<MidPriorityPage />} />
        <Route path="teams/:teamId/players/:playerId/bot/lane" element={<BotLanePage />} />
        <Route path="teams/:teamId/players/:playerId/bot/first-back" element={<BotFirstBackPage />} />
        <Route path="teams/:teamId/players/:playerId/bot/dragons" element={<BotDragonsPage />} />
        <Route path="teams/:teamId/players/:playerId/top/lane" element={<TopLanePage />} />
        <Route path="teams/:teamId/players/:playerId/top/teleports" element={<TopTeleportPage />} />
        <Route path="teams/:teamId/players/:playerId/top/side-lane" element={<TopSideLanePage />} />
        <Route path="teams/:teamId/players/:playerId/support/roams" element={<SupportRoamsPage />} />
        <Route path="teams/:teamId/players/:playerId/support/vision" element={<SupportVisionPage />} />
        <Route path="teams/:teamId/players/:playerId/support/fights" element={<SupportFightsPage />} />
        <Route path="teams/:teamId/players/:playerId/control-wards" element={<ControlWardsPage />} />
        <Route path="teams/:teamId/players/:playerId/duo" element={<DuoPage />} />
        <Route path="teams/:teamId/players/:playerId/duo/:midId" element={<DuoPage />} />
        <Route
          path="*"
          element={
            <Page>
              <h1 className="text-2xl font-bold">Page not found</h1>
            </Page>
          }
        />
      </Route>
    </Routes>
  );
}
