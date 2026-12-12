# Research Assistant

A web application for reading scientific papers with instant hover-triggered definitions for variables, functions, equations, and bibliographic references, plus per-paper note taking.

## Features

- **Upload PDF or Paste Paper URL**: Upload any local scientific paper PDF (drag & drop or file picker) or paste a link (supports direct `.pdf` links and automatically normalizes arXiv `/abs/` and OpenReview `/forum` links).
- **Main Frame + Switchable Side Panel**: Displays the paper in a zoomable, selectable/copyable main frame alongside a side panel dockable on either the **Left** or **Right** side of the viewport:
  - **Upper third**: Explainer area displaying definitions on hover for previously defined **variables**, **functions**, **equations**, and **bibliographic references (`[n]`)** (remains blank when not hovering a defined item).
  - **Lower two-thirds**: Per-paper **Notes** workspace supporting unlinked notes, section-linked notes, and automatic linking to currently selected text in the main frame, with JSON export/import.
- **Click-to-Definition Jump & Back Navigation**: Click any known label or citation to jump directly to its definition/reference in the paper, and return via the **Back** button or `⌥←` (`Alt+←`) / `⌘[` (`Ctrl+[`).
- **Persistent SQLite + JSON Storage**: Automatically caches parsed annotations in `backend/data/papers.db` and per-paper JSON files (`backend/data/annotations/`), with a **Papers** library dropdown, custom paper label renaming, **Reparse** button, and JSON import/export.

## Running Locally (Single Command)

FastAPI serves the compiled browser frontend (`frontend/dist/`) directly, so only the Python backend needs to run.

### 1. Build the Frontend Bundle (first time or after frontend edits)

```bash
cd frontend
npm install
npm run build
```

### 2. Start the Application (FastAPI on port 8000)

```bash
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000** in your browser.

### Optional: Frontend Hot-Reload Development Mode

If you are actively editing frontend code, you can run Vite's dev server alongside FastAPI (`--reload`):

```bash
# Terminal 1 (Backend)
cd backend && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 (Frontend HMR proxy on port 5173)
cd frontend && npm run dev
```

## Running Tests

```bash
cd backend
.venv/bin/pytest -v
```
