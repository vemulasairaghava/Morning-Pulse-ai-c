# Morning Pulse AI

A React and FastAPI implementation of the 37-page **Morning Pulse AI – Evidence-Grounded Temporal Market Intelligence Using Retrieval-Augmented Generation** project report. Chapter 3 supplies the user requirements, Chapter 4 describes the proposed algorithms, and Chapter 5 distinguishes M1 from future work. The dashboard, query view, and library follow its three interface figures.

## Start on Windows

From this folder, with Python 3.11+, Node.js and PostgreSQL installed:

```powershell
python -m venv .venv
./.venv/Scripts/python -m pip install -r requirements.txt
npm.cmd ci
npm.cmd run build
./start.ps1
```

Open http://127.0.0.1:8000. FastAPI serves the compiled React application and the API on the same origin. The launcher uses PostgreSQL from PATH or the usual PostgreSQL 17 Windows installation. It creates a password-protected, loopback-only project database on port 55432 under the ignored .cache directory. Setting DATABASE_URL uses an existing PostgreSQL database instead. Keep .cache/pg-password private. Run the launcher in the foreground to see startup errors.

On Linux, build the frontend as above, set DATABASE_URL to an existing PostgreSQL database, then run `python -m uvicorn pulse.app:app`. For frontend development use `npm run dev` alongside the API. Vite proxies /api to port 8000.

## First use

1. Open the dashboard to read the shared sector news. The backend fetches each configured sector feed on startup if due and once each calendar day (Asia/Kolkata) while running. It catches up on restart and retries failed sectors after an hour. The dashboard checks for updates every 30 seconds. Each item retains its source publication date.
2. For personalized coverage, sign in and add terms to **Watchlist**, or use **Refresh Intel** for an additional topic search. The shared sector feeds work without an account or watchlist.
3. Open **Documents** to filter by source, inspect text or metadata, and follow original URLs. **Timeline** groups dated coverage by story. **Competitors** compares collected records for two search terms.
4. **RAG Query** searches the collected corpus. The hybrid weight sets the dense-search contribution. A cross-encoder reranks candidates. The query page displays evidence and dates separately from accepted model excerpts.
5. Download the daily or weekly PDF on the dashboard. For a daily scheduled refresh and saved per-user briefing, run `python -m pulse.jobs` from a scheduler with the same DATABASE_URL and model environment as the server. No automated messages are sent. For a project-local database use `./start.ps1 -Daily` as the scheduled command.

## Data configuration

GDELT article discovery and Crossref metadata are queried by topic. SEC filings are collected for configured CIKs. Official-company and research/industry RSS or Atom feeds come from operator-supplied public URLs. The PDF specifies these source families but supplies no company registry, CIK list, feed URLs or credentials. Both configuration arrays start empty.

| File or setting | Fields or purpose |
|---|---|
| config/companies.json | Array of objects containing name, aliases, optional cik, and optional type. The type defaults to Company. Product, Person, Technology and Industry entries can also supply aliases for entity resolution. |
| config/sources.json | Array of objects containing url and kind. Use Official Company or Research/Industry for the corresponding public feed. |
| SEC_USER_AGENT | Descriptive identification and contact email supplied by the operator for EDGAR requests. |
| EMBEDDING_MODEL | Sentence Transformer model ID or local path. Implementation default is sentence-transformers/all-MiniLM-L6-v2. |
| RERANK_MODEL | Cross-encoder model ID or local path. Implementation default is cross-encoder/ms-marco-MiniLM-L-6-v2. |
| MIN_RERANK_SCORE | Minimum cross-encoder logit, default 0. Tune with evaluation data when changing rerankers. |
| SEMANTIC_CLUSTERING | Defaults to 1. Set to 0 to run ingestion with lexical story matching only. |
| LLM_ENDPOINT, LLM_MODEL | Operator-selected chat-completions endpoint and model. Set LLM_API_KEY if the endpoint requires authentication. Relevant retrieved text and the question are sent to this endpoint when generation is enabled. |
| COOKIE_SECURE | Set to 1 for HTTPS deployment. |

The first model-backed operation may download model weights. The embedding index is cached locally by content and model identity. For offline use, point the model settings to local model directories.

## Evidence and interpretation

- Canonical URLs and same-source content hashes identify duplicates. Separate publishers retain their own records. Identical syndicated text shares a story and does not count as independent corroboration.
- Source metadata retains the date basis. GDELT supplies an observation date. SEC supplies a filing date. Event timelines use those recorded dates and do not infer when a reported event actually occurred.
- Entity linking uses configured aliases. Event and sentiment labels use transparent keyword rules. Trend counts measure distinct story clusters in adjacent time windows. Competitor comparisons reflect indexed coverage.
- Confidence labels are qualitative. Verification checks primary-source provenance, matching coverage, duplicated text, and potential disagreement in related headlines. These are screening heuristics and cannot establish organizational independence or detect every contradiction.
- The report does not specify an LLM provider, exact models, confidence thresholds, sentiment lexicon or scheduling time. These implementation choices are configurable where indicated above. Generation is extractive: every displayed model-selected claim must be an exact excerpt of its cited record. A missing model configuration leaves source evidence accessible. A lack of relevant evidence produces an explicit insufficient-evidence result.
- The dashboard audio control reads collected headlines using the browser's speech synthesis. The report's figures show additional navigation labels such as “Agentic Dive” and “3D Galaxy” without defining their behavior. The implementation exposes the analytic workflows described in the text.

## Checks

```powershell
./.venv/Scripts/python -m pip install -r requirements-test.txt
./.venv/Scripts/python -m pytest -q
npm.cmd run build
```

Tests use isolated temporary data. They cover account boundaries, repeat ingestion, source attribution, trends, empty evidence, citation enforcement and PDF content. PostgreSQL is the application database. SQLite is used only as an isolated test fixture.

