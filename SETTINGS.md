# Craftlas settings (nothing machine- or app-specific lives in the code)

All server identity, paths, ports and app details are **local settings**, never committed:

| File (untracked) | Holds | Template |
|---|---|---|
| `apps_manifest.json` (or `$FIGCRAFT_MANIFEST`) | the apps you link, server identity, paths, ports, integrations | `apps_manifest.example.json` |
| `apps_runtime.local.json` | per-app services/APKs/databases/aliases for restart + backup tools | `apps_runtime.example.json` |
| `.env`, `.ai-keys.json` | secrets | — |

Top-level keys: `hostDomain`, `hostIp`, `downloadHttpsBase`, `proxyHttpsPort`, `proxyHttpPort`, `selfAppId` (the Studio's own
app id; its own wireframe is read-only inside the Studio), `hubUrl` (optional AI workspace link), `proxyAppId` (app whose
Studio the central proxy also serves). `server` block: `outputDir`, `workspaceRoots`, `cliPath`, `pm2Path`, `pm2Home`,
`engineMcpUrl`, `enginePort`, `downloadHttpsPort/HttpPort`, `androidSdk`, `aiBackend` {url|port, envFile, user, password},
`consoleExtraDirs`, `vault` {mount, outputDir, hubDataDir, agentDir}, `imageAgentBin`.
Per app: `id, manager, displayName, slug, directory, documentName, mcpPort, collabPort, httpsPort, httpPort, systemdUnit,
releaseCommand, pinned, assetDir, devices`. Environment variables `FIGCRAFT_*` override (see `host_config.py`).

Imported repos get a generic `wireframes/AGENTS.md` (from `templates/WIREFRAMES_AGENTS.md`): learn the platform from the
repo itself; no app is special.
