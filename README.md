# AI customer support

An AI email support agent for Musha Living. It reads a Gmail inbox, answers customer emails from a
knowledge base, and hands everything else to a person.

## Repository layout

```
ai-customer-support/
├── backend/     Python service: Gmail poller, AI pipeline, API, evals
├── nginx/       Reverse proxy config (nginx.conf)
└── frontend/    Admin dashboard (Angular + Angular Material)
```

### Backend

Organised in layers:

```
backend/
├── app/
│   ├── main.py          Application entry point (FastAPI app, registers controllers)
│   ├── config/          Settings loaded from .env
│   ├── controller/      HTTP endpoints
│   ├── scheduler/       Inbox poller (the background loop)
│   ├── service/         Business logic: email processing, decisions, replacement rules
│   ├── ai/              Classifier and support agents (Pydantic AI, OpenAI)
│   ├── dto/             Data shapes passed between layers and returned by the models
│   ├── repository/      Database access (Postgres)
│   ├── client/          Gmail API client
│   ├── security/        Login and roles (JWT), inbound filters, reply safety checks
│   └── util/            Email parsing helpers
├── resources/knowledge_base/   Knowledge base source files (Markdown)
├── migrations/         SQL migrations, applied in name order by scripts/migrate.py
├── tests/evals/        Golden emails and the eval runner
├── scripts/            One-off scripts (migrate, knowledge base and demo seeds, create user, OAuth token, Gmail check)
└── docs/               Test emails to send by hand
```

## Quick start with Docker

Needs Docker with Compose, a filled-in `backend/.env` (see `backend/.env.example`) and a root
`.env` with the Postgres user, password and database (see `.env.example`).

```bash
docker compose up -d --build                 # build and start everything
```

Open http://localhost:8080. Every `up` runs the `migrate` service, which applies new migrations,
loads the knowledge base and seeds the demo (`scripts/seed_demo.py`): two logins and a few
example tickets. It is safe to run again; existing users and demo rows are left alone.

| Demo login | Role |
|---|---|
| `admin@mushaliving.co.zw` | Admin |
| `agent@mushaliving.co.zw` | Agent |

Both use the password in `DEMO_PASSWORD` (`backend/.env`). Leave it empty to skip the demo users,
and add real accounts with
`docker compose exec api python -m scripts.create_user you@example.com --name "Your Name" --role admin`.
To start again from an empty database: `docker compose down -v && docker compose up -d --build`.

| Service | What it does |
|---|---|
| `nginx` | Official nginx image with `nginx/nginx.conf`: serves the dashboard and reverse-proxies `/api` and `/health` to `api`. The only published port (`127.0.0.1:8080`, change with `WEB_PORT`) |
| `frontend` | Builds the Angular dashboard into the shared `dashboard` volume, then exits |
| `api` | FastAPI, reachable only inside the Docker network |
| `poller` | Checks the inbox every `POLL_INTERVAL_SECONDS` and answers emails |
| `postgres` | Postgres 18. Data lives in the `pgdata` volume; published on `127.0.0.1:5433` (`POSTGRES_PORT`) for local runs |
| `migrate` | Applies new migrations, loads the knowledge base and the demo data, then exits. `api` and `poller` start after it |

```bash
docker compose logs -f poller                # watch the poller
docker compose up -d --build api poller      # rebuild after backend changes
docker compose up -d --build frontend nginx  # rebuild after frontend changes
docker compose restart nginx                 # reload after editing nginx/nginx.conf
docker compose exec postgres psql -U musha musha   # open a SQL shell
docker compose down                          # stop everything (data stays in the pgdata volume)
```

Run only one poller per inbox: stop the local `watchfiles` poller before starting the containers.

## Running the backend

Run everything from `backend/`. Settings live in `backend/.env` (see `.env.example`). The database
is the compose Postgres: start it with `docker compose up -d postgres` (from the repo root);
`DATABASE_URL` points at `127.0.0.1:5433`.

```bash
cd backend
uv sync                                                          # install dependencies
uv run watchfiles "python -m app.scheduler.inbox_poller" app .env   # poller, restarts on change
uv run fastapi dev app/main.py                                   # API (GET /health)
uv run python -m tests.evals.run_evals                           # evals
uv run python -m scripts.seed_knowledge_base                     # load the knowledge base, only into an empty table
uv run python -m scripts.seed_knowledge_base --sync              # reload it from resources/ (overwrites dashboard edits)
uv run python -m scripts.migrate                                 # apply new migrations
```

## Frontend (dashboard)

An Angular app in `frontend/`, in the colours of takundachidanika.com (including its crossing
background lines). Every list is a data table with search, sorting and paging; every form is
centered.

- **Dashboard** (the landing page): key numbers plus trendlines - ticket volume and the share
  answered by AI (each with a 7-day or 4-week moving average), rolling SLA compliance, first
  response time, pickup and close times, and when customers write - then topics, proposed
  actions, and the escalations most overdue. 7 or 30 days plot per day, 90 days per week.
  Each chart has a table view.
- **Tickets**: the conversation, plus reply and close, close without reply, and reopen.
  A reply is emailed to the customer in the same Gmail thread and removes the `needs-human`
  label, so the assistant answers again if the customer writes back. Demo tickets
  (`demo-` thread ids, marked "Demo - not connected to Gmail") never send or receive email.
- **The whole email trail on one ticket**: every message in the Gmail thread is saved,
  including replies a colleague types straight into Gmail ("Reply sent from Gmail"; they stop
  the pickup clock too). Opening a ticket checks Gmail first, and the poller re-checks open
  tickets every 5 minutes. When Gmail starts a new thread for a reply (changed subject, reply to
  a forward), it joins the customer's ticket if it answers a message we hold, or has the same
  customer and subject (ignoring Re:/Fwd:) within 30 days. If that ticket is escalated, the bot
  stays out of the new thread too. Replies go to the thread the customer wrote in last.
- **Stat cards**: at most four dark cards above each table (tickets, events, knowledge base,
  users, audit log), from `GET /api/stats/{page}`; the dashboard has two rows of four.
- **Clean URLs**: `http://localhost:8080/tickets/4`. Old `/#/...` links still work.
- **Knowledge base**: admins add, edit and delete entries; the next email uses the new text.
  Changes made here survive restarts (the seed only fills an empty table).
- **Notification bell**: new escalations, customer replies on escalated or closed tickets, and
  failed emails from the last 14 days, checked every 30 seconds, with "Mark all as read" per user.
- **SLA rules** (admins): targets for three clocks, with optional overrides per topic, the
  working week, public holidays and the at-risk warning level. See [Service levels](#service-levels).
- **Audit log** (admins): who did what and when - logins (and failed logins), replies, closes,
  reopens, knowledge base and user changes, SLA changes, manual inbox checks, and what the
  assistant did. Each row shows before/after values. The database refuses to edit or delete rows.
  Ticket and entry pages link to their own history.
- **Breadcrumbs** on every page.
- **Assistant** (yellow button, bottom right): answers staff questions from the knowledge base and
  the support data, looks up tickets and drafts replies. It is read-only and never sends email.
  The conversation is kept for the browser tab and cleared on logout.

```
frontend/src/app/
├── core/        Types, API service, login state, token interceptor, route guards, breadcrumbs
├── layout/      Sidebar and page frame, notification bell, assistant chat
├── shared/      Page header, breadcrumbs, status badge, table search, confirm dialog
└── features/    login, dashboard, events, tickets, knowledge-base, users
```

### Service levels

Every clock counts **business hours** only (Harare time): the working week and public holidays
are set on the SLA rules page, and nights, closed days and holidays don't count.

| Clock | Starts | Stops | Default target |
|---|---|---|---|
| First response | the customer's first email | the first reply, by the assistant or a colleague | 30 min |
| Escalation pickup | the ticket is escalated (or reopened) | a colleague replies or closes it | 4 h (payments: 2 h) |
| Time to close | the customer's first email | a colleague closes the ticket | 16 h |

A running clock is *on track*, *at risk* (75% of the target used, configurable) or *overdue*; a
stopped one *met* or *missed*. SLA state is worked out when it is read, so it is always current
and there is no background job. Tickets show a badge and can be filtered to at-risk or overdue;
the bell announces at-risk and breached escalations. The clock maths is in
`backend/app/service/sla_service.py` and tested in `backend/tests/unit` (`uv run pytest tests/unit`).

### Roles

| | Admin | Agent |
|---|---|---|
| Dashboard, events, tickets, conversations, "Check inbox now" | Yes | Yes |
| Reply to, close and reopen tickets | Yes | Yes |
| Assistant, notifications | Yes | Yes |
| Read the knowledge base | Yes | Yes |
| Add, edit and delete knowledge base entries | Yes | No |
| SLA rules, audit log | Yes | No |
| Manage users | Yes | No |

Create the first admin (asks for the password, at least 10 characters):

```bash
cd backend
uv run python -m scripts.create_user you@example.com --name "Your Name" --role admin
```

### Running the frontend

Needs Node 24 (`frontend/.nvmrc`; run `nvm use` in `frontend/`).

```bash
cd frontend
npm install
npm start          # http://localhost:4200, /api goes to the API on 127.0.0.1:8000
npm run build      # builds to frontend/dist/dashboard/browser
```

After `npm run build`, the API serves the dashboard itself at http://127.0.0.1:8000/.
