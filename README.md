# AI customer support

An AI support agent for Musha Living. It answers customer emails (Gmail) and WhatsApp chats
(Twilio) from a knowledge base, hands everything else to a person, and gives the team a dashboard
for tickets, service levels and the knowledge base.

Open source under the [MIT license](LICENSE): use it, change it and run it for your own business.

## Use it for your own business

The repository is set up for Musha Living, but nothing in the code is tied to it. To make the
agent yours, change these and leave the rest alone:

| What | Where |
|---|---|
| What the agent knows: products, delivery, returns, policies | `backend/resources/knowledge_base/*.md`, or the Knowledge base page in the dashboard |
| How it sounds, and the languages it replies in | `backend/resources/knowledge_base/brand-and-tone.md` |
| What must always go to a person | `backend/resources/knowledge_base/escalation-rules.md` |
| The WhatsApp welcome menu | `backend/resources/whatsapp/menu.json` |
| Your inbox, WhatsApp number and AI models | `backend/.env` (start from `backend/.env.example`) |
| The test emails that prove a change did not break anything | `backend/tests/evals/golden_emails.py` |

Write your own test emails before you change a prompt or a model, then run the evals after every
change. That is how you know the agent got better and not worse.

Ideas for taking it further: more channels (web chat, Facebook, SMS replies), your order or stock
system as a tool the agent can call, other languages, or a different AI provider.

## Architecture

The diagrams follow the [C4 model](https://c4model.com). Their sources (Excalidraw and the shared
`model.json`) are in [`documentation/c4/c4/`](documentation/c4/c4/).

### Level 1: System context

Who uses the system and the outside services it depends on.

![C4 level 1: system context diagram](documentation/c4/01-level-1-context.gif)

### Level 2: Containers

The parts that run (dashboard, API, email poller, database) and how they talk to Gmail, Twilio
and the AI provider.

![C4 level 2: container diagram](documentation/c4/02-level-2-container.svg)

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

The easy way is `./start.sh`: it checks the env files, builds and starts everything, waits for
the dashboard and prints the links. `./start.sh --tunnel` also starts the Cloudflare tunnel from
`~/.cloudflared/config.yml` (for WhatsApp); `--stop`, `--status` and `--logs` do what they say.

```bash
docker compose up -d --build                 # build and start everything
```

Open http://localhost:8080. The API docs are at http://localhost:8080/docs (Swagger UI) and
`/redoc`; log in with `POST /api/auth/login`, then paste the `token` into **Authorize**. Like the
dashboard, they are only reachable from this machine, never through the tunnel.

Every `up` runs the `migrate` service, which applies new migrations, loads the knowledge base and
seeds the demo (`scripts/seed_demo.py`): two logins and a few example tickets. It is safe to run again; existing users and demo rows are left alone.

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

## WhatsApp and SMS (Twilio)

Optional. With no `TWILIO_*` settings the system handles email only, exactly as before.

**WhatsApp** is two-way and works like email: the same AI decision, safety checks, escalation,
SLA clocks, audit log and dashboard. Each phone number has one open ticket at a time; after it is
closed, the next message opens a new one. While a ticket is escalated a colleague replies from
the ticket page ("Reply on WhatsApp"); the bot still answers general questions the knowledge base
covers (adding that a colleague has the earlier request), and otherwise sends a short holding note,
at most once every 2 hours. WhatsApp only allows free-form
replies within 24 hours of the customer's last message; after that the reply box explains why it
is disabled.

**SMS** is one-way: the customer gets a text when their ticket is closed (by a colleague) or
expires, if we have their phone number (WhatsApp tickets always do). The text comes from a fixed
template, ends with "This is an automatic SMS, replies are not read.", and is sent once per close.
Each text and its delivery status show on the ticket page.

**Auto-close**: answered tickets close themselves when the customer has not replied for 7 days
(set on the SLA rules page; 0 turns it off). Escalated tickets never close on their own. The
poller runs this every 5 minutes.

### Setting it up (sandbox and trial)

1. In the Twilio console, open *Messaging > Try it out > Send a WhatsApp message* and join the
   sandbox from your phone (send the join code to +1 415 523 8886).
2. Fill in `backend/.env`: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`,
   `TWILIO_WHATSAPP_FROM=whatsapp:+14155238886`, `ALLOWED_PHONES` (your number, E.164), and for SMS
   `TWILIO_SMS_FROM` (your Twilio number) and `SMS_ENABLED=true`. A trial account texts only
   numbers verified in the console.
3. Start the tunnel. With a Cloudflare named tunnel (fixed hostname): in Cloudflare's Zero Trust
   dashboard give the tunnel a public hostname whose service is `http://nginx:8081`, put its token
   in the root `.env` as `CLOUDFLARE_TUNNEL_TOKEN`, then run `docker compose --profile whatsapp up -d`.
   Without one, `docker compose --profile whatsapp-quick up -d` starts a quick tunnel and
   `docker compose logs tunnel-quick` shows its `https://....trycloudflare.com` address (new on
   every restart).
4. Set `PUBLIC_BASE_URL` in `backend/.env` to that address (no trailing slash) and run
   `docker compose up -d api poller`.
5. In the sandbox settings, set *When a message comes in* to `<PUBLIC_BASE_URL>/api/twilio/whatsapp`
   (HTTP POST). Delivery updates come back to `/api/twilio/status` on their own.
6. Optional, for the tap-to-pick welcome menu: `cd backend && uv run python scripts/create_whatsapp_menu.py`,
   put the printed `TWILIO_MENU_CONTENT_SID` in `backend/.env` and run `docker compose up -d api`.

**Welcome menu.** A short greeting ("Hi", "Mhoro", "Sawubona") gets a welcome and a list of
ready-made questions instead of an AI reply. A tap (or typing the item's number) asks that
question; "Talk to a person" hands the ticket to a colleague. The questions live in
`backend/resources/whatsapp/menu.json`; rerun the script after editing it. Without a ContentSid
the menu goes out as a numbered text list. Test messages to send from your phone are in
`backend/docs/test-whatsapp.md` (local only, not committed).

Only those two paths are reachable through the tunnel (nginx's internal port 8081); the dashboard
stays on localhost. Every webhook must carry a valid Twilio signature for `PUBLIC_BASE_URL`, and
only numbers in `ALLOWED_PHONES` are handled.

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
uv run python -m scripts.seed_knowledge_base                     # add knowledge-base entries never seeded before (keeps dashboard edits and deletions)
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

### Answer, then hand over

Some requests always go to a colleague: a refund, a payment problem, a specific order's status,
changing or cancelling an order, or asking to be called back. If the same message also asks a
general question ("I want a refund - what is your refund policy?"), the assistant answers that
question from the knowledge base and then says a colleague will pick up the request. It never
approves or promises anything; if its answer fails the safety checks, the customer gets the plain
acknowledgement instead. General questions alone (prices, contact details, branches, hours,
policies) are simply answered. The store's own phone numbers, emails and website, taken from the
`company` knowledge-base section, are the only contact details a reply may contain.

### Assignment and reminders

Every escalated ticket is assigned to an agent automatically (admins only when no agent is
active). The pick is: online agents first (seen on the dashboard in the last 15 minutes), then
the fewest open escalations, then whoever has waited longest since their last assignment.
Admins can reassign from the ticket page; agents can "Take it". The tickets list has an
"Assigned to me" filter, the Users page shows "Last seen", and the bell shows "Assigned to you".

If the assignee is offline and nobody has replied 15 minutes after assignment, they get a
reminder; 30 minutes after that the ticket moves to the next agent (both times set on the SLA
rules page, which can also turn auto-assignment off). The poller runs this about once a minute.
Reminders are always recorded in the audit log, but they are only emailed when
`ASSIGNMENT_EMAILS=true`; the demo users' addresses are not real, so give agents real emails on
the Users page first. `DASHBOARD_URL` sets the link in the email.

### Enquiries and tickets

Not every conversation is a ticket. A customer who only asks for information (prices, branches,
policies) and gets an answer from the assistant is an **enquiry**, listed on the Enquiries page.
It becomes a **ticket**, for good, as soon as it needs a colleague: the assistant escalates it, a
colleague replies or reopens it, or someone presses "Make it a ticket". The Tickets page, its stat
cards, assignment and the escalation SLA clocks only cover tickets; the dashboard counts both
("Conversations: x tickets, y enquiries"). Enquiries still close themselves after the auto-close
period.

### Photos, videos and files

Customers can send photos, videos, voice notes and PDFs on WhatsApp or by email. They are stored
in the `media` volume (`MEDIA_DIR`) and shown in the message on the ticket page: photo thumbnails
that open larger, video and voice-note players, and PDFs to download. A message with files always
goes to a colleague.

- **Checks**: only JPEG, PNG, WebP, HEIC, PDF, MP4, 3GP and OGG, recognised from the file's own
  bytes (a renamed file or an SVG/HTML file is refused); at most 10 files a message and
  `MEDIA_MAX_MB` (16) each. Refused files are noted on the message and never stored. WhatsApp
  files are downloaded only from Twilio's own API address.
- **AI note**: for each customer photo, the vision model (`VISION_MODEL`) writes a short note for
  colleagues ("a solar panel with a cracked corner"). It is shown only on the ticket page: it is
  never sent to the customer and never used to decide a reply. `VISION_NOTES=false` turns it off.
- **Sending files**: colleagues can attach up to 5 files to a reply. By email they go as
  attachments. On WhatsApp, Twilio fetches each file from a signed link that expires after an hour
  (`/api/twilio/media/...`, the only extra path the tunnel lets through); customers' files can
  never be reached that way.
- Files are only served to logged-in staff, with headers that stop the browser running anything.

### Roles

| | Admin | Agent |
|---|---|---|
| Dashboard, events, tickets, conversations, "Check inbox now" | Yes | Yes |
| Reply to, close and reopen tickets | Yes | Yes |
| Assistant, notifications | Yes | Yes |
| Read the knowledge base | Yes | Yes |
| Add, edit and delete knowledge base entries | Yes | No |
| SLA rules (incl. auto-close), audit log | Yes | No |
| Reply to WhatsApp tickets | Yes | Yes |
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

## License

[MIT](LICENSE) © 2026 Takunda Chidanika. You are free to use, modify and sell what you build on
it, as long as the license notice stays with the code. It comes with no warranty: test it with
your own data before you let it answer real customers.
