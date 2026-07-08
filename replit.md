# Windows Control Agent

An AI-powered Windows desktop automation agent (screen scraping + mouse/keyboard control, with a Gemini-driven autonomous mode) imported from an external repo. It lives in `windows-agent/` as a standalone Python project — it does **not** run inside this Replit web workspace.

## Run & Operate

- `pnpm --filter @workspace/api-server run dev` — run the API server (port 5000)
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from the OpenAPI spec
- `pnpm --filter @workspace/db run push` — push DB schema changes (dev only)
- Required env: `DATABASE_URL` — Postgres connection string

### Windows Control Agent (`windows-agent/`)

This is a **Windows-only Python desktop app** — it cannot run in this Linux-based Replit workspace or web preview. It requires Windows-specific libraries (`pywinauto`, `pyautogui`, `winocr`, a Tkinter GUI) that need real Windows OS APIs (screen capture, UI Automation, keyboard/mouse control). To use it, download `windows-agent/` and run it on an actual Windows machine:

```bash
pip install -r windows-agent/requirements.txt
python windows-agent/src/main.py
```

See `windows-agent/README.md` for full setup, CLI flags, and the Gemini-powered autonomous "AI Task" mode.

## Stack

- pnpm workspaces, Node.js 24, TypeScript 5.9
- API: Express 5
- DB: PostgreSQL + Drizzle ORM
- Validation: Zod (`zod/v4`), `drizzle-zod`
- API codegen: Orval (from OpenAPI spec)
- Build: esbuild (CJS bundle)

## Where things live

- `windows-agent/src/main.py` — entry point (argparse, admin check, GUI launch, AI task CLI)
- `windows-agent/src/modules/` — screen scraper (UIA + OCR + color), input automation, AI command executor, Gemini/OpenRouter clients, agent config
- `windows-agent/src/gui/app.py` — Tkinter dashboard
- `attached_assets/` — reference PDFs/images/logs from the original project research
- The `artifacts/api-server` and `artifacts/mockup-sandbox` folders are the unmodified Replit web scaffold — no web app has been built here yet

## Architecture decisions

- `windows-agent/` is a standalone Windows-only Python project, unrelated to the pnpm web workspace. It was imported as-is from an external GitHub repo for reference/editing, not to be run or hosted here.

## Product

Not applicable yet for the web workspace — no web app has been built. The `windows-agent/` Python app itself: an AI-powered Windows automation tool that scans the screen (UI Automation + OCR + color detection) and lets an AI (Gemini/OpenRouter) or JSON script drive mouse/keyboard actions.

## User preferences

- The `windows-agent/` project must run on Windows, not inside this Replit workspace — do not attempt to wire it up as a web service or workflow here.

## Gotchas

- `windows-agent/` depends on Windows-only libraries (`pywinauto`, `winocr`, Tkinter GUI) — it will not install or run in this Linux container. Point users to run it locally on Windows.

## Pointers

- See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details
