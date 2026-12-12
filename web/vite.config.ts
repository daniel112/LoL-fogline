import { execSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Shown in the footer. The deploy script passes VITE_APP_VERSION (the Docker build has no .git);
// locally it's read from git and marked "dev".
function appVersion(): string {
  if (process.env.VITE_APP_VERSION) return process.env.VITE_APP_VERSION;
  try {
    const git = (cmd: string) => execSync(`git ${cmd}`, { stdio: ["ignore", "pipe", "ignore"] }).toString().trim();
    return `v${git("rev-list --count HEAD")} · ${git("rev-parse --short HEAD")} · dev`;
  } catch {
    return "dev";
  }
}

export default defineConfig({
  define: { __APP_VERSION__: JSON.stringify(appVersion()) },
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  // One .env at the repo root; only VITE_* variables reach the browser.
  envDir: fileURLToPath(new URL("..", import.meta.url)),
  server: { port: 5174 },
  preview: { port: 4174 },
});
