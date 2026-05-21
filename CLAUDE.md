# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Silverfish (衣鱼) is a knowledge graph visualization system. It parses Obsidian-style Markdown wiki files into a structured entity-relationship dataset, then renders them as an interactive 3D force-directed graph. The project has been adapted from a novel character relationship parser into a general-purpose knowledge base/wiki graph viewer.

## Tech Stack

- **Frontend**: Vue 3 (Composition API), Vite, `3d-force-graph`, Three.js, D3.js, Axios
- **Backend**: Flask, Flask-CORS, OpenAI SDK (for LLM analysis mode), Pydantic
- **Data**: Obsidian Markdown → `parse_wiki.py` → `wiki_dataset.json` → static API

## Development Commands

### macOS (primary dev environment)

**Frontend** (`frontend/`):
```bash
cd frontend && npm install
cd frontend && npm run dev      # Vite dev server on :3000, proxies /api to :5002
cd frontend && npm run build    # Production build to frontend/dist/
```

**Backend** (`backend/`):
```bash
cd backend && python -m venv .venv
cd backend && .venv/bin/pip install -r requirements.txt
cd backend && .venv/bin/python run.py   # Flask on :5002
```

**Environment**: Create `.env` in the project root:
```env
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL_NAME=gpt-4o-mini
```

> **Note**: Root `package.json` scripts (`setup:backend`, `backend`) use Windows paths (`.\.venv\Scripts\...`). On macOS, run the commands above directly.
> **Note**: Python 3.10/3.11 required. Do not use 3.14 — `camel-oasis==0.2.5` is incompatible.

## High-Level Architecture

### Data Flow (Wiki Mode)

The primary data path is static, not LLM-driven:

```
wiki/*.md  →  backend/scripts/parse_wiki.py  →  backend/data/wiki_dataset.json
                                                    ↓
frontend on mount  →  GET /api/silverfish/wiki  →  GraphVisualizer.vue
```

- `parse_wiki.py` parses YAML frontmatter and `[[filename|alias]]` wiki links from Markdown files.
- Directory names map to entity types: `entities/` → `entity`, `concepts/` → `concept`, `sources/` → `source`, `syntheses/` → `synthesis`, `queries/` → `query`.
- Wiki links become `social`/`work` relationships.
- To add or update wiki data: modify files in `wiki/`, then re-run `python backend/scripts/parse_wiki.py`.

### Backend

- **`backend/app/__init__.py`**: Flask app factory. Registers blueprint at `/api/silverfish`.
- **`backend/app/api/silverfish.py`**: API routes. Key endpoints:
  - `POST /analyze` — accepts text upload (multipart) or JSON, returns `{session_id}`
  - `GET /status/<id>` — polling endpoint for analysis progress
  - `GET /wiki` — serves static `backend/data/wiki_dataset.json`
- **`backend/app/services/relationship_service.py`**: `RelationshipService` with in-memory session storage (`self.sessions: Dict`). Text is chunked (4500 chars, 800 overlap) and processed in parallel via `ThreadPoolExecutor`.
- **`backend/app/services/relationship_agents.py`**: LLM prompt templates for entity/relationship extraction and aggregation.
- **`backend/app/utils/llm_client.py`**: Thin OpenAI-compatible client wrapper.

### Frontend

- **`frontend/src/views/SilverfishView.vue`**: Main view. Holds upload UI, analysis state, expert cards, and the bottom summary panel. Auto-loads wiki dataset on mount via `loadWikiDataset()`.
- **`frontend/src/components/GraphVisualizer.vue`**: 3D graph renderer. Key internals:
  - Uses `ForceGraph3D` with `CSS2DRenderer` for HTML labels.
  - Custom `nodeThreeObject` builds a Three.js `Group` per node: sphere mesh + atmosphere glow + `SpriteText` label.
  - Background starfield is a `THREE.Points` particle system (~6000 particles) with custom GLSL shaders for motion and color.
  - Node layout is controlled by a custom d3-force `sphere_layout` that constrains nodes within a spherical shell (inner ~80, outer ~500), replacing the previous flat disk constraint.
  - Post-processing: `UnrealBloomPass` for glow effects.
  - Props: `:data`, `:layoutMode`, `:showLinks`, `:showStarfield`, `:showSummaryPanel`. Emits: `select-node`, `select-edge`, `clear-selection`, `toggle-panel`, `toggle-starfield`.
- **`frontend/src/api/silverfish.js`**: Axios instance with `baseURL: '/api/silverfish'`.
- **Vite proxy**: `frontend/vite.config.js` proxies `/api` to `http://127.0.0.1:5002`.

### Key Data Structures

The frontend expects data in this shape (from `wiki_dataset.json` or LLM analysis):

```js
{
  entities: [
    { id: "Name", type: "concept|source|synthesis|entity|query", degree: number, description: "..." }
  ],
  relationships: [
    { source: "A", target: "B", relation: "...", type: "family|social|romance|conflict|work", weight: number, evidence: "..." }
  ],
  overview: {
    overview_text: "...",
    entity_count: number,
    relationship_count: number,
    top_entities: [...],
    relation_type_counts: { family: n, social: n, ... },
    // ... optional fields
  }
}
```

### State & Interaction Flow

- `SilverfishView` manages `result`, `selectedEntityId`, `selectedRelation`, `showSummaryPanel`, `showStarfield`.
- `graphData` computed normalizes `result` into `{ nodes, links }` for `GraphVisualizer`.
- Node click → `handleNodeSelect` → highlights related nodes/links via `updateHighlights` in `GraphVisualizer`, and opens entity sidebar in `SilverfishView`.
- Graph-to-sidebar sync is one-way (graph click updates sidebar; sidebar card click does not zoom graph).
- Search uses `graphVisualizerRef.value.focusNode(id)` to fly camera to a node.
