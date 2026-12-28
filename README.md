# VibeStack

**Describe an app in plain English. Eight AI agents design it, build it, test it, repair their own mistakes and run it live.** You get a full-stack web app: a React frontend on a FastAPI, Flask or Django backend, with a database, logins, roles and tests.

| Start page | The design, before anything is built | A generated app |
|---|---|---|
| ![Start page with eight complete apps](frontend/public/guide/start.webp) | ![Tables, connections and status flows of a class booking app](frontend/public/guide/design.webp) | ![Dashboard of a generated clinic app](docs/screenshots/generated-app.webp) |

## What using it looks like

There is no public demo link here, because every build uses a paid AI key. A live demo is available on request, and [Run it](#run-it) shows how to start it on your computer, also without a key.

1. Open the site and press **Try it now as a guest**. There is nothing to type.
2. A **clinic app** builds in front of you, usually in less than a minute. A short tour explains the screen.
3. Sign in to the app with one click as Admin, Patient, Doctor or Receptionist. **View as** switches between them, so you can see what each role may see and do.
4. Press the logo to reach the start page. Pick one of eight complete apps and look at its architecture, or choose **Describe your own**.
5. Ask for a change in the chat, such as *"add reviews with a 1–5 star rating"*, and watch version 2 being built. **What happened** explains the build in plain words. **Engineer view** shows the code, the tests and every fix.

An app of your own takes about 2 to 4 minutes when the site is quiet. If every builder is busy, your build waits in line and starts by itself.

The site has its own guide, from the first build to downloading the code:

![The guide: quick start and table of contents](docs/screenshots/guide.webp)

<details>
<summary>Show the whole guide as a picture</summary>

![The complete guide page](docs/screenshots/guide-full.webp)

</details>

## How it works

Most AI app builders hand over code that nobody ran. VibeStack is a LangGraph state machine that writes as little code as possible with AI, and checks everything it writes.

```
prompt ─▶ Architect ─▶ Planner ─▶ Code Generator ─▶ Validator ──ok──▶ Packager ─▶ zip + live app
          requirements, files in    business rules +  │ static, import,
          design, rule   build      the app's look    │ boot, contract,
          tests          order                        │ edge-case and
                                                      │ rule tests
                                                      ▼ fail
                                        Error Classifier ─▶ Reflector ─▶ Validator   (while it makes progress)
                                                             │ reads, searches, stages a fix,
                                                             │ runs the failing tests
                                                             ▼ no progress
                                                       Circuit Breaker ─▶ diagnostic report
```

A follow-up message makes the Architect edit the design, only the changed business logic is written again, and the whole app is tested as a new version. Any version can be restored. When a version fails, **Keep fixing** continues with the same code and **Rebuild from scratch** writes it again.

### The ideas worth explaining

| Idea | Why it matters | Where |
|---|---|---|
| **The AI writes only the business logic** | Models, schemas, routes, login and the React app are verified templates. The Code Generator writes only the custom actions (`app/services/<entity>.py`) and the look, and repairs may change only those files. Less AI-written code means fewer bugs and faster builds. | `agent/nodes.py`, `agent/healing.py` |
| **Workflows can be data** | The eight ready-made apps contain no AI-written code. Their workflows, such as releasing money from escrow with both ledger entries, are lists of steps that one verified interpreter runs in a single transaction. | `agent/flows.py` |
| **The design is checked, not only the code** | An app can pass every test and still be useless, because its visitors cannot see what they want to buy. After each AI design, a check without AI looks for roles that cannot see what they need and for personal records that everybody can see. The design goes back once with the exact problem. | `agent/analysis.py` |
| **Tests come before the code** | The Architect writes rule tests from the requirements, without seeing any code. They run once against the verified templates first: a test about standard behaviour that fails there is wrong and is removed. Guessed addresses are corrected without AI. | `agent/testwriter.py` |
| **AI tests are kept honest** | The Reflector may claim that a rule test contradicts the requirements. A judge (a separate AI call) decides. Contract and edge-case tests come from the design without AI and can never be removed. | `agent/testwriter.py`, `agent/bughunt.py` |
| **Healing stops when it stops helping** | There is no fixed "3 attempts". A repair counts as progress if a later check is reached, fewer tests fail or the error is a new one. Without progress it escalates: fast model → strong model → verified template. Bad repairs are rolled back, and two tests that fail in turn are sent to the judge. | `agent/healing.py` |
| **A busy machine is not a bug** | When the system stops an app for lack of memory or threads, the same code is tested again instead of being "repaired". | `agent/sandbox.py` |
| **The Reflector uses tools** | It reads files, searches, lists routes, stages a fix and runs the failing tests before it answers, in at most 6 calls. MCP servers and plugins can add tools. | `agent/tools.py`, `agent/mcp_tools.py` |
| **One contract, three frameworks** | FastAPI, Flask and Django apps answer in exactly the same way, so the tests, the frontend and the healing loop are shared. | `agent/stacks.py`, `agent/templates/` |
| **Everything is explainable** | Every agent writes to a ledger: who did what, to which file, why, with which tools, and the exact diff. | `agent/ledger.py` |

## What it builds

**The design** (`agent/state.py`) supports:
- typed fields, limits, unique values, links between tables with delete rules, and indexes
- status flows, e.g. `draft → running → done | failed`; a forbidden change returns 409
- roles that people pick at sign-up or that an admin assigns
- visible, private and admin-only tables. Staff who work with a private record can also read, but not change, the record it belongs to: a doctor sees whose appointment it is
- actions with business rules. A status that belongs to an action, such as "paid", cannot be set by editing the record
- live updates over Server-Sent Events
- optional features: refresh tokens with reuse detection, account lockout, an audit log, rate limits, and row locks for actions that move money or stock

**Every generated project contains:**

| | |
|---|---|
| Frontend | React and Tailwind without a build step: a dashboard, lists with board and calendar views, search, filters and CSV export, and a page per record with its progress, linked records and history. Buttons appear only when the step is possible and allowed for the role. |
| Backend | models, schemas, business logic, routes, scrypt passwords, JWT logins, RFC 7807 errors, request ids, `/health` and `/ready` |
| Database | Alembic or Django migrations, created and applied once to prove that they work |
| Sample data | named people with a login for every role and dozens of linked records, made without AI (`agent/demodata.py`). Dates and yearly allowances move with today, and totals add up. |
| Tests | contract, edge-case and rule tests |
| Delivery | Dockerfile, docker-compose with Postgres, Makefile, GitHub Actions, README and the change ledger |

**Ready-made apps** (`agent/blueprints/`): clinic, sales CRM, escrow marketplace, helpdesk, inventory, library, class booking and project tracker. Each brings tests of its own rules, which pass in all three frameworks. You see the architecture, the permissions and the rules before you build it, and you can customise the design first.

**Six descriptions to start from** (`frontend/lib/ideas.ts`): restaurant, hotel, online courses, parcel delivery, leave requests and event tickets.

## The platform

- **Projects and versions** in Postgres (SQLite locally). LangGraph checkpoints use the same database, so an interrupted build continues at the next agent after a restart.
- **Design review:** the build pauses until you approve the design, edit it or ask for a change in words. Guests see it when they customise a ready-made app.
- **Several visitors at once:**
  - Builds beyond `MAX_CONCURRENT_RUNS` wait in line. The page shows the place, and a restart does not lose the line.
  - Live apps beyond `MAX_PREVIEWS` go to sleep. The next click wakes one within seconds, with its data and logins.
  - Unused live apps also make room before a build would run out of memory (`agent/memory.py`).
- **Sandbox:** generated code runs as an unprivileged user, without secrets and with limits on memory, CPU, processes and files. The user id is random and checked first, because Linux counts a user's threads over the whole host, which other containers may share.
- **Guests:** one click creates a private account and builds a clinic app. Guest builds use the fast model, `GUEST_RUNS_PER_DAY` a day.
- **Any model provider:** Gemini by default (Gemini 4 Carbon designs and does the hard repairs, Gemini 3.8 Flash writes the business logic). Groq, OpenRouter and any OpenAI-compatible API also work. Every call has a deadline and a fallback model, and every build has a budget in money and tokens.
- **MCP:** Claude Desktop, Cursor or VS Code can build and edit projects through `/mcp/`, and the Reflector can use tools of other MCP servers ([docs/MCP.md](docs/MCP.md)).
- **Plugins:** one `.py` file adds files, checks, prompt rules or tools. Nine are included ([docs/PLUGINS.md](docs/PLUGINS.md)).
- **Optional, off by default:** build workers with a Redis queue, S3 storage for zips, and one-click deploys of generated apps to Kubernetes ([docs/DEPLOY.md](docs/DEPLOY.md)).
- **Operations:** JSON logs with request ids, Prometheus metrics at `/api/metrics`, optional Sentry, and `/api/ready`, which reports the memory in use, the number of live apps and how far away the database is.

## Limits

- An AI build can still fail, and an app that passes its tests can still have a weak design. Read the design before you approve it.
- It builds business applications with tables, roles and workflows, not games or unusual interfaces. Generated apps have no payment or e-mail integration.
- Roles that people pick at sign-up see only their own private records. A teacher who signs up cannot see the enrolments of their students; a role assigned by an admin can.
- The sandbox isolates processes inside one container. It is not a virtual machine, and network access is not blocked.

## Repository layout

```
backend/
  agent/              the agents (plain Python, one idea per file)
    graph.py          LangGraph wiring + command line
    nodes.py          one function per agent
    state.py          the design (ProjectSpec) and the graph state
    analysis.py       requirement coverage, and who sees too little or too much
    flows.py          workflows as data
    healing.py        error classes, finding the file, when to stop
    testwriter.py     rule tests, calibration, the judge
    bughunt.py        static checks and bug tracking
    sandbox.py        import -> boot -> tests, with OS limits
    memory.py         the server's real memory limit
    codegen.py        renders the templates and derives tests from the design
    demodata.py       realistic sample data
    frontend.py       the generated frontend's config and contract check
    tools.py          the Reflector's tools; mcp_tools.py adds external ones
    llm.py            model tiers, fallback, deadlines, cost
    prompts.py        every prompt in one place
    fake_llm.py       a model stand-in for tests and offline demos
    blueprints/       the eight ready-made apps and their rule tests
    templates/        common, sqlalchemy, fastapi, flask, django, frontend
  app/                the platform: accounts, projects, builds and their waiting line, live apps, MCP server
  plugins/            the included plugins
  evals/              15 benchmark prompts and the ablation runner
  tests/              unit, graph, HTTP, sandbox and end-to-end tests
frontend/             Next.js site and guide (static export, served by the backend)
docs/                 deployment, MCP, plugins
```

## Run it

```bash
cd backend
pip install -c constraints.txt -e ".[dev]"
export LLM_PROVIDER=gemini GEMINI_API_KEY=...    # or FAKE_LLM=1 to run without a key
uvicorn app.main:app --reload --port 8000

cd frontend && npm install && npm run dev        # http://localhost:3000
```

`python scripts/check_llm.py` (in `backend/`) checks that the configured models answer. The backend also serves the site from `frontend/out/`. After a `git pull`, run `npm run build` in `frontend/`, or port 8000 shows the old one.

Without the site:

```bash
python -m agent.graph "a library where members borrow books, max 3 open loans" --stack django
```

### Docker and Railway

```bash
cp .env.example .env && docker compose up --build    # http://localhost:8000
```

On Railway:
1. Deploy from the `Dockerfile`. The health check is `/api/health`.
2. Add a **Postgres** service in the same region and set `PLATFORM_DATABASE_URL=${{Postgres.DATABASE_URL}}`.
3. Set `LLM_PROVIDER` and its API key, `SECRET_KEY` (a long random text) and `ADMIN_EMAILS`.
4. Set a budget per build: `MAX_COST_PER_RUN_USD=1` and `MAX_TOKENS_PER_RUN=400000`. A custom app needs roughly 60,000 to 100,000 tokens, more with repairs.

A volume at `/data` is optional: zips that are gone after a deployment are packed again from the saved files. All settings are in [`.env.example`](.env.example).

## Tests and evals

```bash
cd backend
pytest -q                                          # about 290 tests, no model or key needed
CHROMIUM_PATH=... python scripts/ui_smoke.py out/  # the whole product in a browser (server with FAKE_LLM=1 on port 8766)
python -m evals.run --fake --ablation              # the eval harness offline
python -m evals.run --hard --ablation              # with a real model; costs money
```

GitHub Actions also runs the tests against a real Postgres, builds the site, walks through the product in a browser, runs the sandbox tests inside the real Docker image and checks the Kubernetes files.

The ablation compares the full system with four variants:
- **fixed-3:** always at most 3 repairs
- **no-tools:** the Reflector answers in one shot
- **no-calibration:** rule tests are not checked against the verified templates
- **no-rule-tests:** rule tests are written but kept out of validation

It reports the pass rate, repairs, bugs found and fixed, escaped bugs, tokens, cost and time, and writes them to `evals/results/`.
