# CLAUDE.md - Congress.dev AI Assistant Guide

## Project Overview

Congress.dev is a full-stack application that parses, analyzes, and visualizes US Congressional legislation. It ingests US Code XML and bill data from govinfo.gov, parses legislative actions, predicts codification changes, and presents diffs between current and predicted US Code. The production site is at [congress.dev](https://congress.dev).

## Repository Structure

```
congress-dev/
├── backend/              # Python backend (Flask API, FastAPI API, parser, DB models)
│   ├── congress_api/     # Legacy Flask/Connexion REST API (port 9090)
│   ├── congress_fastapi/ # Modern FastAPI REST API (port 9091 → 8080 internal)
│   ├── congress_parser/  # Core legislation parsing engine
│   ├── congress_db/      # SQLAlchemy ORM models and DB session management
│   └── .alembic/         # Database migrations (Alembic)
├── frontend/             # Legacy React SPA (port 3000) — Blueprint.js, Nivo charts
├── hillstack/            # Modern Next.js 15 app (port 3001) — MUI, tRPC, Prisma
├── .docker/              # Docker Compose configs (dev, prod, local)
├── .github/workflows/    # CI/CD (tests on push, deploy on master)
├── openapi/              # OpenAPI 3.0 specification (congress.yaml)
├── scripts/              # Deployment and data import scripts
└── sql/                  # Reference SQL schema files
```

## Tech Stack

### Backend (Python)
- **Flask API** (`congress_api`): Legacy REST API using Connexion + OpenAPI spec
- **FastAPI** (`congress_fastapi`): Modern async API with 8 route modules
- **SQLAlchemy ~1.4**: ORM with PostgreSQL (psycopg2-binary)
- **Alembic**: Database migrations (`backend/.alembic/`)
- **Parsing**: lxml for XML, spacy for NLP, litellm for LLM integration, pgvector for vector search (chromadb until its vectors are complete)
- **Python version**: 3.13 in Docker and CI

### Frontend — Legacy (`frontend/`)
- React 18, React Router v5, react-scripts (CRA with react-app-rewired)
- Blueprint.js v5 for UI components
- Nivo v0.88 for data visualization charts
- Prettier for formatting (tabWidth: 4, double quotes, semicolons)

### Frontend — Modern (`hillstack/`)
- Next.js 15 with Turbopack, React 19, TypeScript
- MUI v7 for UI components
- tRPC v11 + TanStack React Query for type-safe API calls
- Prisma 7 ORM (mirrors backend DB)
- NextAuth v5 (beta) for authentication (Google OAuth)
- Biome for linting/formatting (indent: 4, single quotes)
- Package manager: **pnpm** (10.18.2)

### Database
- PostgreSQL 16
- Database name: `us_code_2025`
- Default credentials (dev): `parser`/`parser`

### Infrastructure
- Docker Compose for local development and production
- Self-hosted GitHub Actions runner for CI/CD
- Deployment: push to `master` triggers build and deploy

## Common Commands

### Backend

```bash
# Setup virtual environment
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -e .

# Run Flask API
python3 -m congress_api

# Run FastAPI
uvicorn congress_fastapi.app:app --host 0.0.0.0 --port 8080

# Run tests
cd backend && pytest congress_parser

# Import data
python3 -m congress_parser.importers.releases --all   # US Code releases (--list, --release 119-154)
python3 -m congress_parser.importers.releases --add-links  # Releases imported by parser version 1
python3 -m congress_parser.importers.bills       # Bill data
python3 -m congress_parser.importers.amendments  # Amendments to bills
python3 -m congress_parser.importers.actions     # What new bills change (--outdated, --bill 119-hr-1, --report)
python3 -m congress_parser.importers.votes       # Votes (--year 2026 --all fills gaps)
python3 -m congress_parser.importers.statuses    # Actions, committees, subjects, related bills (--replace)
python3 -m congress_parser.importers.sections    # Where the sections of bills come from (--bill 119-hr-1 shows them)
python3 -m congress_parser.importers.embeddings  # Vectors of the US Code for search, only what changed
python3 -m congress_parser.importers.bill_embeddings  # Vectors of bills, to search within them, only what changed

# Compare embedding models on bills (needs no database with --ollama)
python3 -m congress_parser.benchmarks.embeddings --ollama http://localhost:11434 --model ollama/nomic-embed-text

# Check that searches within a bill find the right sections (needs 119-hr-1 in the database)
python3 -m congress_parser.benchmarks.bill_search

# Run Alembic migrations
cd backend && alembic upgrade head

# Make an account an admin (it must have signed in once)
cd backend && python3 -m congress_parser.set_role someone@example.com admin
```

### Frontend (Legacy)

```bash
cd frontend
yarn install
yarn start       # Dev server on port 3000
yarn build       # Production build
yarn test        # Run tests
yarn format      # Prettier formatting
```

### Hillstack (Modern Frontend)

```bash
cd hillstack
pnpm install
pnpm dev           # Dev server on port 3001 (Turbopack)
pnpm build         # Production build
pnpm typecheck     # TypeScript type checking
pnpm check         # Biome lint + format check
pnpm check:write   # Biome auto-fix
pnpm db:generate   # Prisma migrate dev
pnpm db:migrate    # Prisma migrate deploy
pnpm db:push       # Push schema to DB
pnpm db:studio     # Open Prisma Studio
```

### Docker

```bash
# Full development stack
docker-compose -f .docker/docker-compose.yml up -d

# Local frontend with remote API (api.congress.dev)
bash scripts/start_local.sh

# Production build and deploy
docker-compose -f .docker/docker-compose.yml -f .docker/docker-compose.prod.yml build
bash scripts/start_prod.sh
```

## Code Style and Conventions

### Python (Backend)
- **Linter**: Flake8 with max line length 88, max complexity 18
- **Ignored rules**: E501, Q000, D103, D100, D101, D102, D107, Q002, D205, D400, E203, E266, W503
- Follow existing patterns in each module — Flask API uses Connexion controllers, FastAPI uses routers with dependency injection
- Database models live in `congress_db/models.py` using SQLAlchemy declarative base
- FastAPI route pattern: `congress_fastapi/routes/<domain>.py` → `congress_fastapi/handlers/<domain>.py` → `congress_fastapi/db/<domain>.py`

### JavaScript/TypeScript (Hillstack)
- **Formatter/Linter**: Biome (replaces ESLint + Prettier)
- Indent width: 4 spaces
- Single quotes in JS/JSX
- Import organization: auto-sorted by Biome
- Path alias: `~/` maps to `src/`
- TypeScript strict mode enabled
- All server-side code in `src/server/`; tRPC routers in `src/server/api/`

### JavaScript (Legacy Frontend)
- **Formatter**: Prettier (tabWidth: 4, double quotes, semicolons, trailing commas)
- Path aliases configured in `jsconfig.json` for components, context, pages, styles

## Commits and Pull Requests

Work is tracked in Linear (team key `LAP`). Start every commit message subject and every PR title with the ticket ID, followed by a colon and a short description:

```
LAP-5: Add design doc for MCP legislation server
```

- Use the ticket the work belongs to; if a commit spans several tickets, use the primary one and mention the others in the body.
- If there is no ticket, ask for one or create it before committing rather than omitting the prefix.
- The Linear branch name (e.g. `mustyoshi/lap-5-...`) can be used for the branch; the ticket ID in the commit and PR title is what matters.

## Architecture Notes

### Dual API Design
The backend has two API implementations sharing the same database:
- `congress_api` (Flask): Legacy, runs on port 9090, uses Connexion with OpenAPI spec
- `congress_fastapi` (FastAPI): Modern replacement, runs on port 8080 (mapped to 9091), has 8 route modules: members, legislation, legislation_version, search, user, stats, uscode, committees

Both import models from `congress_db` and use the same PostgreSQL database.

### Dual Frontend Design
The project is migrating from the legacy React SPA to a modern Next.js app:
- `frontend/`: Legacy CRA app (Blueprint.js), port 3000, talks to Flask API
- `hillstack/`: Modern Next.js 15 app (MUI + tRPC + Prisma), port 3001, talks directly to DB via Prisma and to APIs via tRPC

### Parser Pipeline (`congress_parser`)
The core parsing engine has three main processes:
1. **US Code Parsing**: Converts ~600MB+ XML from govinfo.gov into a hierarchical tree structure
2. **Legislation Parsing**: Downloads bills, parses amendment actions, predicts codification changes
3. **Diff Generation**: Computes diffs between current US Code and predicted changes from bills

Key modules:
- `importers/`: Data ingestion (releases, bills). `uscode_parser.py` reads the US Code XML without a database; increase its `PARSER_VERSION` when the same XML would be stored differently, and import the releases again with `--replace`. Use `congress_db/releases.py` to get the latest release, never `created_at` or a fixed id
- `actions/`: Legislative action parsing and application. `edits.py` reads the edits in the text of a clause, `apply.py` makes them and says why it couldn't. Increase `PARSER_VERSION` in `parser.py` when the same bill would get other diffs, and parse the bills again with `importers.actions --outdated`
- `sections.py`: Matches the sections of a bill with its earlier versions, and how much of their text is new. Increase `MATCHER_VERSION` when the same bill would get other matches, the nightly import then does all bills again
- `utils/congresses.py`: Which Congresses to import, from the date. Don't write the number of a Congress anywhere else
- `appropriations/`: Federal spending analysis
- `bioguide/`: Legislator biographical data
- `prompt_runners/`: LLM-based analysis. `llm.py` runs every call and records its tokens; tasks, prompts, models and provider keys are set at `/admin/ai` in hillstack and stored in the `prompts` schema. Never return or log `llm_provider.api_key`
- `uscode_vectors.py`: Search of the US Code by meaning. Vectors of different models can't be compared, so search uses the previous model until the chosen one (task `uscode_search` at `/admin/ai`) is complete
- `bill_search.py`: Search within a bill, by words in its clauses and in what they change in the US Code, and by meaning for a short list of related sections (task `bill_search` at `/admin/ai`)
- `synonyms.py`: What laws call the things that people search for, such as SNAP for food stamps. When a search misses something, add the words here and the search to `SEARCHES` in `benchmarks/bill_search.py`
- `benchmarks/embeddings.py`: Compares embedding models on bills. What a model needs before a text is in `KNOWN_MODELS` in `prompt_runners/embeddings.py`
- `run_through.py`: Main orchestration
- `compare.py`: Diff computation

### Database Schema
Multi-schema PostgreSQL design (see `hillstack/prisma/schema.prisma` for full schema):
- **public**: Core legislation, versions, content, actions, votes, legislators, committees
- **appropriations**: Federal spending data
- **authentication**: User accounts and sessions
- **prompts**: LLM prompt management and batch results
- **sensitive**: User-specific data (bill tracking, LLM queries)

Key enums (from `congress_db/models.py`):
- `LegislationType`: hr, s, hjres, sjres, hconres, sconres, hres, sres
- `LegislationChamber`: house, senate
- `LegislationVersionEnum`: ih, rh, rs, eh, es, enr, etc. (bill version stages)

## Environment Variables

### Backend
| Variable | Default | Description |
|----------|---------|-------------|
| `db_user` | `parser` | PostgreSQL username |
| `db_pass` | `parser` | PostgreSQL password |
| `db_table` | `us_code_2025` | Database name |
| `db_host` | `0.0.0.0:5432` | Database host:port |
| `STAGE` | `dev` | Environment (dev/prod) |
| `PORT` | `9090` | API port |
| `CACHE_HEADER_TIME` | `0` | HTTP cache header duration |
| `USC_ARCHIVE_DIR` | `usc` | Where the archives of US Code releases are kept |

### Hillstack
| Variable | Description |
|----------|-------------|
| `DATABASE_URL` | PostgreSQL connection string |
| `NODE_ENV` | development/production |
| `NEXT_PUBLIC_APP_URL` | Frontend URL |
| `NEXTAUTH_URL` | NextAuth callback URL |
| `AUTH_SECRET` | NextAuth secret |
| `GOOGLE_CLIENT_ID` | OAuth client ID |
| `GOOGLE_CLIENT_SECRET` | OAuth client secret |

### Legacy Frontend
| Variable | Description |
|----------|-------------|
| `REACT_APP_API_URL` | Backend API URL (Flask) |
| `REACT_APP_API_V2_URL` | Backend API URL (FastAPI) |

## Testing

- **Framework**: pytest
- **Test location**: `backend/congress_parser/tests/`
- **Test files**: `test_actions.py`, `test_cite_parser.py`, `test_parser.py`, `test_uscode_parser.py`, `test_releases.py`, ...
- **Config**: `backend/pytest.ini` (pythonpath = congress_parser)
- **Run**: `cd backend && pytest congress_parser`
- **CI**: Runs on every push via GitHub Actions (`.github/workflows/tests.yml`)

## CI/CD Pipeline

1. **Tests** (`.github/workflows/tests.yml`): Runs on every push to any branch. Sets up Python 3.13 venv, installs from `requirements.txt`, runs `pytest congress_parser`.
2. **Deploy** (`.github/workflows/deploy.yml`): Triggers on push to `master`. Pulls latest code, builds Docker containers with production compose overlay, runs `scripts/start_prod.sh`.

## Key Files for Common Tasks

| Task | Files |
|------|-------|
| Add a new API endpoint (FastAPI) | `backend/congress_fastapi/routes/`, `handlers/`, `db/`, `models/` |
| Add a new API endpoint (Flask) | `backend/congress_api/controllers/`, `openapi/congress.yaml` |
| Modify DB schema | `backend/congress_db/models.py`, `backend/.alembic/`, `hillstack/prisma/schema.prisma` |
| Add a new page (Next.js) | `hillstack/src/app/<route>/page.tsx` |
| Style a page (Next.js) | `docs/design/hillstack-style.md`, `hillstack/src/components/ui/`, `/styleguide` |
| Add a new page (React) | `frontend/src/pages/` |
| Add a tRPC router | `hillstack/src/server/api/` |
| Modify parsing logic | `backend/congress_parser/actions/`, `run_through.py` |
| Add new data importer | `backend/congress_parser/importers/` |
| Update Docker config | `.docker/docker-compose.yml` |
| Write a report (PDF) | `docs/reports/report.css`, copy `docs/reports/2027-01/`, build with `scripts/build_report.js` |
