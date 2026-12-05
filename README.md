# Research Assistant

A web application for reading scientific papers with instant hover-triggered variable definitions.

## Features

- **Upload PDF or Paste Paper URL**: Upload any local scientific paper PDF (drag & drop or file picker) or paste a link (supports direct `.pdf` links and automatically normalizes arXiv `/abs/` and OpenReview `/forum` links).
- **Main Frame + Switchable Side Panel**: Displays the paper in a zoomable main frame alongside a side panel that can be docked on either the **Left** or **Right** side of the viewport.
- **Automatic Variable Indexing (Python Backend)**: Powered by FastAPI and PyMuPDF (`pymupdf`), the backend extracts exact word/symbol bounding boxes, merges subscripted math notation (e.g., `d_k`, `W_Q`, `θ_t`), and indexes variable definitions with their exact reading position.
- **Prior-Only Hover Lookup**: Hovering over a word in the main frame displays its definition in the side panel **only** if it is a variable defined *previously* in the paper. Hovering over non-variables (or variables prior to their definition) leaves the side panel completely empty.

## Running Locally

### 1. Start the Python Backend (FastAPI on port 8000)

```bash
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Start the React Frontend (Vite on port 5173)

```bash
cd frontend
npm run dev
```

Then open [http://localhost:5173](http://localhost:5173) in your browser.

## Running Tests

```bash
cd backend
.venv/bin/pytest -v
```
