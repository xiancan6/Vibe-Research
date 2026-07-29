# Vibe-Research Cross-Device Cloud Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Publish one zero-cost HTTPS Vibe-Research service that works from phone and desktop while the Windows PC is off, and keeps the user's non-secret data across devices.

**Architecture:** A single Docker image builds the Vite UI and serves it from FastAPI under the same origin. A storage boundary selects the existing local filesystem when `DATABASE_URL` is absent and Neon PostgreSQL when it is present. Public Cloud mode requires a bearer key, while LLM credentials remain device-local.

**Tech Stack:** React 19, TypeScript, Vite, FastAPI, Python 3.11, psycopg 3, PostgreSQL/Neon, Docker, Render Blueprint, pytest.

## Global Constraints

- Actual recurring cost must remain 0 yuan; do not choose a paid tier, free trial that converts to paid, payment-method verification path, or automatic billing.
- Use Render Free plus Neon Free only; document Render's idle wake delay instead of adding a paid or third-party keep-alive service.
- `VR_API_KEY` and `DATABASE_URL` are deployment secrets and must never be committed.
- LLM keys, theme, and sidebar state stay in browser local storage; no silent upload of those values.
- The cloud container must not attempt to read or control the Windows 同花顺 client.
- Write a failing behavioral test before every production-code change, run it red, then implement the smallest green change.

---

### Task 1: Establish a green cross-platform baseline

**Files:**
- Modify: `backend/tests/test_fixes.py:228-250`
- Modify: `frontend/src/components/layout/Layout.tsx:1-30`
- Modify: `frontend/src/pages/DecisionAnalysis.tsx:1-220`

**Interfaces:**
- Consumes: `cli_runtime.run_cli_stream`, Lucide icon exports, existing decision-card component props.
- Produces: Windows-independent CLI timeout test and a successful `npm.cmd run build` baseline.

- [x] **Step 1: Write the failing Windows interpreter test fixture**

Replace the fake CLI binary with the running interpreter and add the import:

```python
import sys

monkeypatch.setitem(cli_runtime._CLI_DEFS, "fake", {
    "bins": [sys.executable],
    "delivery": "stdin",
    "build_args": lambda _: ["-c", "import time; print('x', flush=True); time.sleep(30)"],
    "env": {},
})
```

- [x] **Step 2: Run the focused test and confirm it fails for the intended reason before the fixture change**

Run: `C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_fixes.py::test_run_cli_stream_timeout -q`

Expected: FAIL because Windows cannot resolve `python3`, not because the timeout branch is absent.

- [x] **Step 3: Apply the minimal fixture change and verify the timeout behavior**

Run: `C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_fixes.py::test_run_cli_stream_timeout -q`

Expected: PASS and the exception message contains `超时`.

- [x] **Step 4: Repair the existing TypeScript blockers without changing page behavior**

Add `Brain` to the Lucide import in `Layout.tsx`; remove unused `useCallback` and `Database` imports from `DecisionAnalysis.tsx`; make the decision-card props declare the existing `icon`, `title`, and `subtitle` inputs.

- [x] **Step 5: Verify both baselines**

Run:

```powershell
C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest -q -m "not live"
npm.cmd run build
```

Expected: all offline backend tests pass and Vite emits `frontend/dist`.

- [x] **Step 6: Commit the baseline repair**

```bash
git add backend/tests/test_fixes.py frontend/src/components/layout/Layout.tsx frontend/src/pages/DecisionAnalysis.tsx
git commit -m "fix: restore cross-platform build baseline"
```

### Task 2: Add a storage boundary with real local fallback and PostgreSQL mode

**Files:**
- Create: `backend/storage.py`
- Create: `backend/tests/test_storage.py`
- Modify: `backend/requirements.txt`

**Interfaces:**
- Consumes: `VR_DATA_DIR`, optional `DATABASE_URL`, existing report size/type validation.
- Produces: `get_storage() -> Storage`, with `get_document(key, default)`, `put_document(key, value)`, `list_reports()`, `save_report(meta, blob)`, `get_report(report_id)`, `delete_report(report_id)`, `save_decision(payload)`, and `load_decisions(code, limit)`.

- [x] **Step 1: Write failing storage behavior tests using a temporary real filesystem**

```python
def test_file_storage_round_trips_a_document(tmp_path):
    store = FileStorage(tmp_path)
    store.put_document("watchlist", ["600519"])
    assert store.get_document("watchlist", []) == ["600519"]

def test_file_storage_round_trips_a_report(tmp_path):
    store = FileStorage(tmp_path)
    store.save_report({"id": "r1", "name": "a.pdf", "ext": ".pdf", "size": 3, "industry": "未分类", "ts": 1}, b"pdf")
    assert store.get_report("r1") == (b"pdf", "a.pdf")
```

- [x] **Step 2: Run the new tests and confirm red**

Run: `C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_storage.py -q`

Expected: FAIL with `ModuleNotFoundError: No module named 'storage'`.

- [x] **Step 3: Implement `FileStorage` and the shared storage protocol**

Use atomically replaced JSON files under `VR_DATA_DIR`; keep reports under `VR_DATA_DIR/myreports`; preserve the existing 25 MB validation in `myreports.py`, not in the store. Return `(blob, original_name)` from `get_report` and `None` for a missing report.

- [x] **Step 4: Extend the failing tests for PostgreSQL selection and schema initialization**

```python
def test_get_storage_uses_postgres_when_database_url_is_set(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/db")
    assert isinstance(get_storage(), PostgresStorage)
```

- [x] **Step 5: Implement `PostgresStorage` and add psycopg**

Add `psycopg[binary]>=3.1` to `backend/requirements.txt`. Create idempotent tables `vr_documents`, `vr_reports`, and `vr_decisions` on first PostgreSQL use. Store JSON with `jsonb`, report bytes with `bytea`, and order decision history by its saved timestamp descending. Keep database connection details private in `DATABASE_URL`.

- [x] **Step 6: Verify storage tests and the complete offline suite**

Run:

```powershell
$env:PYTHONUTF8='1'
C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pip install -r requirements.txt
C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_storage.py -q
C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest -q -m "not live"
```

Expected: filesystem storage tests and existing local API tests pass; actual Neon integration remains deferred until credentials are supplied.

- [x] **Step 7: Commit the storage boundary**

```bash
git add backend/storage.py backend/tests/test_storage.py backend/requirements.txt
git commit -m "feat: add portable cloud storage boundary"
```

### Task 3: Move user data and existing domain modules behind the storage boundary

**Files:**
- Modify: `backend/portfolio.py`
- Modify: `backend/myreports.py`
- Modify: `backend/decision/engine.py`
- Modify: `backend/app.py`
- Modify: `backend/tests/test_fixes.py`
- Modify: `backend/tests/test_reports_and_security.py`
- Create: `backend/tests/test_user_data_api.py`

**Interfaces:**
- Consumes: `storage.get_storage()`.
- Produces: unchanged portfolio/report/decision API payloads and authenticated `GET`/`PUT /api/user-data/{kind}` for `watchlist` and `notes` only.

- [x] **Step 1: Write failing portfolio persistence tests against a temporary `VR_DATA_DIR`**

```python
def test_portfolio_persists_through_storage(tmp_path, monkeypatch):
    monkeypatch.setenv("VR_DATA_DIR", str(tmp_path))
    assert pf.add_holding("600519", 100, 10)["holdings"][0]["code"] == "600519"
    assert pf.get_portfolio()["holdings"][0]["shares"] == 100
```

- [x] **Step 2: Run the focused test and confirm red after it is changed to expect storage behavior**

Run: `C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_fixes.py::test_portfolio_persists_through_storage -q`

Expected: FAIL before `portfolio.py` delegates to `get_storage()`.

- [x] **Step 3: Adapt `portfolio.py`, `myreports.py`, and `DecisionEngine`**

Use document key `portfolio` for holdings/closed data; keep local legacy migration when no database is configured. Replace `report_path` consumption with a `get_report` payload so `app.py` returns a `Response` from bytes in either mode. Save and load decisions through `Storage` while retaining the `StockDecision` public model.

- [x] **Step 4: Write failing API tests for the shared user-data contract**

```python
def test_user_data_rejects_unknown_kind(client):
    assert client.get("/api/user-data/theme").status_code == 404

def test_user_data_round_trips_watchlist(client):
    assert client.put("/api/user-data/watchlist", json={"data": ["600519"]}).status_code == 200
    assert client.get("/api/user-data/watchlist").json()["data"] == ["600519"]
```

- [x] **Step 5: Implement the two endpoint methods and value validation**

Accept only a deduplicated list of six-digit codes for `watchlist`; accept only a list of note objects containing string `id`, `kind`, `title`, `content` and numeric `ts`, capped at 200 records. Return HTTP 400 for malformed payloads and HTTP 404 for any other kind.

- [x] **Step 6: Verify the domain and API behavior**

Run:

```powershell
C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_fixes.py tests/test_reports_and_security.py tests/test_user_data_api.py -q
C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest -q -m "not live"
```

Expected: original local behavior remains intact and new shared-data behavior passes.

- [x] **Step 7: Commit domain persistence**

```bash
git add backend/portfolio.py backend/myreports.py backend/decision/engine.py backend/app.py backend/tests
git commit -m "feat: persist Vibe data across devices"
```

### Task 4: Make the React application mobile-usable and sync user-owned lists

**Files:**
- Modify: `frontend/src/components/layout/Layout.tsx`
- Modify: `frontend/src/index.css`
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/lib/watchlist.ts`
- Modify: `frontend/src/lib/notes.ts`
- Modify: `frontend/src/pages/Watchlist.tsx`
- Modify: `frontend/src/pages/Notes.tsx`

**Interfaces:**
- Consumes: `/api/user-data/watchlist`, `/api/user-data/notes`, existing access-key header helper.
- Produces: a desktop sidebar at `md+`, mobile drawer below `md`, and asynchronous best-effort cloud synchronization that preserves browser-local fallback.

- [x] **Step 1: Write the intended front-end behavior as compile-checked type contracts**

Add API client signatures:

```ts
userData: <T>(kind: "watchlist" | "notes") => get<T>(`/user-data/${kind}`),
saveUserData: <T>(kind: "watchlist" | "notes", data: T) => request<T>(`/user-data/${kind}`, "PUT", { data }),
```

Then run `npm.cmd run build` and confirm it fails because `PUT` is not currently accepted by the request method type.

- [x] **Step 2: Implement the smallest typed request extension**

Extend the request method union with `"PUT"`; preserve auth headers and error handling. Run `npm.cmd run build` again and confirm it moves past this API contract.

- [x] **Step 3: Add best-effort watchlist and note cloud synchronization**

Keep `localStorage` as an immediate cache. On page mount, fetch remote data and replace local state only when a valid remote payload arrives. After add/delete/clear, update local storage first, then fire-and-forget the corresponding API save while ignoring network errors. Do not sync LLM settings or live-quote toggle.

- [x] **Step 4: Implement the mobile navigation boundary**

At `<md`, hide the fixed desktop aside, show a compact top bar, and open the existing nav in a fixed overlay drawer. Close it on route change and when the backdrop is clicked. Use `px-3 py-4` for mobile main content and retain the current desktop `px-6 py-6` from `sm` upward.

- [x] **Step 5: Verify type/build behavior**

Run: `npm.cmd run build`

Expected: TypeScript exits 0 and `frontend/dist` contains `index.html` and assets.

- [x] **Step 6: Commit mobile and synchronization work**

```bash
git add frontend/src
git commit -m "feat: add mobile navigation and shared user data"
```

### Task 5: Package the full stack for Render Free and document local migration

**Files:**
- Create: `Dockerfile`
- Create: `.dockerignore`
- Create: `render.yaml`
- Create: `backend/migrate_local_data.py`
- Modify: `backend/app.py`
- Modify: `README.md`
- Modify: `backend/README.md`
- Create: `backend/tests/test_cloud_runtime.py`
- Create: `backend/tests/test_local_migration.py`

**Interfaces:**
- Consumes: `PORT`, `DATABASE_URL`, `VR_API_KEY`, `VR_DISABLE_LOCAL_SYNC`.
- Produces: same-origin SPA serving, Docker health endpoint, Render Blueprint, and explicit one-time local data migration command.

- [x] **Step 1: Write failing FastAPI static-serving tests**

```python
def test_spa_fallback_serves_index_when_dist_exists(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<div id='root'></div>", encoding="utf-8")
    monkeypatch.setenv("VR_FRONTEND_DIST", str(tmp_path))
    app = build_app()
    assert TestClient(app).get("/decision").status_code == 200
```

- [x] **Step 2: Run the focused test and confirm red**

Run: `C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_cloud_runtime.py::test_spa_fallback_serves_index_when_dist_exists -q`

Expected: FAIL because the current app does not serve a built frontend.

- [x] **Step 3: Expose the configured app and add SPA fallback**

Expose `build_app()` returning the configured FastAPI instance. Add a final non-API fallback to `index.html` after the API routes, while keeping the module-level `app` for existing Uvicorn startup. When `VR_DISABLE_LOCAL_SYNC=1`, do not start the Windows portfolio sync scheduler.

- [x] **Step 4: Add container and Blueprint files**

Use a Node 22 build stage to run `npm ci` and `npm run build`; copy `frontend/dist` into the Python 3.11 runtime. Set `CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000}"]`. Define one `web` service in `render.yaml` using `runtime: docker`, `plan: free`, `healthCheckPath: /api/health`, `VR_DISABLE_LOCAL_SYNC: "1"`, and `sync: false` for `DATABASE_URL` and `VR_API_KEY`.

- [x] **Step 5: Add an explicit local migration script**

`migrate_local_data.py` must require `DATABASE_URL`, read the local FileStorage source, copy documents/reports/decisions to Postgres, print count totals, and never delete the local source. Test its dry-run count calculation with a temporary FileStorage fixture.

- [ ] **Step 6: Build and run the image locally**

Run:

```powershell
docker build -t vibe-research:local .
docker run --rm -e PORT=10000 -e VR_DISABLE_LOCAL_SYNC=1 -p 10000:10000 vibe-research:local
```

In a separate shell run:

```powershell
Invoke-WebRequest http://127.0.0.1:10000/api/health
Invoke-WebRequest http://127.0.0.1:10000/decision
```

Expected: both return HTTP 200; `decision` returns the SPA rather than JSON or 404.

- [ ] **Step 7: Commit packaging and documentation**

```bash
git add Dockerfile .dockerignore render.yaml backend/migrate_local_data.py backend/app.py backend/tests/test_cloud_runtime.py README.md backend/README.md
git commit -m "feat: package zero-cost cloud deployment"
```

### Task 6: Deploy and verify actual cross-device access

**Files:**
- Modify only if deployment feedback identifies a verified defect.

**Interfaces:**
- Consumes: a user-owned Render account, Neon account, `DATABASE_URL`, `VR_API_KEY`, and GitHub repository access.
- Produces: Render `onrender.com` URL and live proof from desktop and 390 px mobile viewport.

- [ ] **Step 1: Push the reviewed commits to the configured GitHub branch**

Run: `git push origin feature/portfolio-decision-agent`

Expected: remote branch contains the deployment files; do not force-push.

- [ ] **Step 2: Create Neon Free project and obtain the pooled PostgreSQL URL**

Set `DATABASE_URL` only in Render's secret-variable interface. Do not paste it into terminal output, source files, commits, or chat.

- [ ] **Step 3: Create Render Blueprint from `render.yaml`**

Choose the Free plan and set a fresh `VR_API_KEY` in Render's secret-variable interface. Copy the resulting service URL and enter that access key in the Vibe-Research Settings page on each device.

- [ ] **Step 4: Verify live behavior**

Check `/api/health`, root SPA, a portfolio write/read, a watchlist write/read, and a note write/read over the public URL. Then inspect the same URL at 390 px and desktop width. Record whether the first request had a free-tier wake delay.

- [ ] **Step 5: Commit only verified deployment documentation changes**

Do not commit secrets or provider credentials. If the README needs the actual service URL, add it only if the user explicitly wants the address published.

## Plan self-review

- Coverage: Tasks 1-5 implement every design-section requirement; Task 6 handles the only user-login-dependent external actions.
- Placeholder scan: no unresolved placeholder marker, unspecified interface, or deferred implementation step appears above.
- Consistency: all persistent domain data uses `Storage`; only browser preferences and LLM credentials remain local. The React client calls the same-origin API rendered by the Docker/Render service.
