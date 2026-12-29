import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const BACKEND_HOST = "127.0.0.1";
const BACKEND_PORT = Number(process.env.AETHER_BACKEND_PORT ?? "8765");
const UI_PORT = Number(process.env.AETHER_UI_PORT ?? "5173");
const ALLOWED_DEV_ORIGINS = new Set([
  `http://127.0.0.1:${UI_PORT}`,
  `http://localhost:${UI_PORT}`,
]);

/**
 * Server-side Node middleware that prevents cross-origin pages from abusing
 * the local Vite proxy to reach the authenticated FastAPI backend.
 */
function aetherProxyGuard(): Plugin {
  return {
    name: "aether-proxy-guard",
    configureServer(server) {
      server.middlewares.use("/api", (req, res, next) => {
        const fetchSite = req.headers["sec-fetch-site"];
        if (typeof fetchSite === "string" && fetchSite !== "same-origin" && fetchSite !== "none") {
          res.statusCode = 403;
          res.setHeader("Content-Type", "application/json");
          res.end(JSON.stringify({ detail: "Cross-site requests to local proxy are blocked" }));
          return;
        }

        const origin = req.headers.origin;
        if (typeof origin === "string" && !ALLOWED_DEV_ORIGINS.has(origin)) {
          res.statusCode = 403;
          res.setHeader("Content-Type", "application/json");
          res.end(JSON.stringify({ detail: "Disallowed Origin for local proxy" }));
          return;
        }

        if (req.headers["x-aether-ui"] !== "1") {
          res.statusCode = 403;
          res.setHeader("Content-Type", "application/json");
          res.end(JSON.stringify({ detail: "Missing required AETHER UI request header" }));
          return;
        }

        next();
      });
    },
  };
}

export default defineConfig(() => {
  // Read strictly from Node process env (never VITE_*), so no secret is exposed to browser bundles.
  const sessionToken = process.env.AETHER_SESSION_TOKEN ?? "";

  return {
    plugins: [react(), tailwindcss(), aetherProxyGuard()],
    server: {
      host: "127.0.0.1",
      port: UI_PORT,
      strictPort: true,
      watch: {
        ignored: ["**/src-tauri/**", "**/src-tauri"],
      },
      proxy: {
        "/health": {
          target: `http://${BACKEND_HOST}:${BACKEND_PORT}`,
          changeOrigin: true,
        },
        "/api": {
          target: `http://${BACKEND_HOST}:${BACKEND_PORT}`,
          changeOrigin: true,
          configure: (proxy) => {
            proxy.on("proxyReq", (proxyReq) => {
              if (sessionToken) {
                proxyReq.setHeader("Authorization", `Bearer ${sessionToken}`);
              }
              proxyReq.setHeader("X-Aether-Client", "vite-dev-proxy");
            });
          },
        },
      },
    },
  };
});
