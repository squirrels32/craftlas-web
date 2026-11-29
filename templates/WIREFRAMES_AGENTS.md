# Wireframes — agent guide

This folder holds the design wireframe of the app in the parent folder. It is generic: it works the same for any app
and any platform. Nothing here is specific to one app; learn the app from its own code.

## What is here
- `*.figcraft` — the wireframe document (screens, components, prototype links). Edit it through the wireframe tools
  (MCP), never by hand.
- `scan-wireframe.json` — the layout spec: every screen and component described from the code (positions, sizes,
  colours, texts, `source` = file:line). It is the record of what the **app code** currently looks like.
- `commit-baseline.json` — per-screen snapshot of the last version committed to the code.
- `commits.json`, `release-status.json`, `review.json` — history and status written by the tools. Don't edit.

## First: learn the platform
Before changing anything, find out what the app is built with from its own files — never assume:
- Look at build/manifest files (`package.json`, `build.gradle(.kts)`, `pubspec.yaml`, `*.xcodeproj`, `Cargo.toml`, …),
  the UI framework (Compose, React Native, Flutter, SwiftUI, web, …) and how screens and navigation are declared.
- Find the build/run/release commands in the repo (README, scripts, CI config). Use those, don't invent new ones.
- If a stack playbook exists in the code-to-wireframe skill for this platform, read it; if not, write down what you learn
  for this platform there as you go.

## Rules
1. **Wireframe ↔ code mapping**: layer names follow the code's own names (component / function / view), and every
   screen or component keeps `source = file:line`. Use them to find the code to change.
2. **Wireframe-only vs app changes**: when asked to change the wireframe, change only the wireframe. When asked to
   apply/commit to the app, change only the code so it matches the wireframe exactly, and report the files changed.
   Editing the wireframe is never a substitute for changing the code.
3. **Prove it**: a screen is only "committed" when the new texts are in the source and the code actually changed.
   Moves/resizes: check the diff.
4. **Interaction**: every new control needs its real behaviour; if none is defined, add it with a clear TODO and say so.
   Keep keyboard/remote/screen-reader focus order working on platforms that have it.
5. **Versions & release**: bump the version the platform's updater compares (build number / versionCode / build) on
   every release; use the repo's own release script.
6. **Never** commit secrets, never commit the `wireframes/` folder unless the repo already tracks it, never push or
   promote to production without the user saying so.
7. Keep this file generic. App-specific notes belong in the app's own README/AGENTS.md, not here.
