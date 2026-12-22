"""Seed the demo: dashboard logins plus a few tickets, messages and events.

    uv run python -m scripts.seed_demo

docker compose runs this on every `up` (in the migrate service). Safe to run again: users that
exist are left as they are, and demo rows are only inserted once. Demo Gmail ids start with
"demo-", so they never clash with real emails.
"""

from datetime import UTC, datetime, timedelta

from app.config.settings import settings
from app.repository import user_repository
from app.repository.database import connect
from app.security.auth import hash_password

USERS = [
    ("admin@mushaliving.co.zw", "Musha Admin", "admin"),
    ("agent@mushaliving.co.zw", "Musha Agent", "agent"),
]

SIGN_OFF = f"{settings.company_name} support"
NOW = datetime.now(UTC)

# Each ticket: thread id, customer, subject, category, status, proposed action, hours ago,
# and its messages as (direction, body).
TICKETS = [
    (
        "demo-thread-1", "rudo.chikore@gmail.com", "Which solar kit should I get?",
        "solar-kits", "answered", None, 52,
        [
            ("in", "Hi,\n\nWe have load-shedding most evenings. I want lights for 3 rooms and I'd "
                   "like to watch my 32 inch TV as well. Which kit would you recommend?\n\nRudo"),
            ("out", "Hi Rudo,\n\nThe SK-Home fits what you need. It has a 100 W panel, a 40 Ah "
                    "battery, 6 LED bulbs and a 12 V socket for a TV up to 32 inches, and runs "
                    f"the lights and the TV for about 5 hours.\n\n{SIGN_OFF}"),
        ],
    ),
    (
        "demo-thread-2", "chipo.banda@gmail.com", "Lights going off early",
        "solar-kits", "answered", None, 30,
        [
            ("in", "Hi,\n\nMy SK-Lite lights only last about 2 hours at night. It's meant to be "
                   "about 8 hours. Is something wrong with the battery?\n\nChipo"),
            ("out", "Hi Chipo,\n\nMost short nights come from the panel not getting enough sun. "
                    "Please try this first:\n1. Check that nothing shades the panel between "
                    "9 am and 3 pm.\n2. Wipe the dust off the panel with a damp cloth.\n3. Check "
                    "that the panel cable is pushed fully into the PANEL socket.\n4. Switch "
                    "everything off and let the kit charge for one full sunny day.\n\nIf the "
                    "lights still go off early, reply with your order number and when the kit "
                    f"arrived, and a colleague looks at it.\n\n{SIGN_OFF}"),
        ],
    ),
    (
        "demo-thread-3", "rumbi.zhou@gmail.com", "Cracked wardrobe panel",
        "furniture", "escalated", "deliver-panels", 20,
        [
            ("in", "Hi,\n\nPanel 4 of my MF-W2 wardrobe arrived cracked down the middle. The box "
                   "looked fine. My order number is ML-28840.\n\nRumbi"),
            ("out", "Hi Rumbi,\n\nThank you for your message. A colleague will reply within one "
                    f"business day.\n\n{SIGN_OFF}"),
        ],
    ),
    (
        "demo-thread-4", "tatenda.moyo@gmail.com", "Charged twice",
        "orders-and-payments", "escalated", None, 9,
        [
            ("in", "Hello,\n\nI paid for my TV stand with EcoCash and the money went out twice. "
                   "Order ML-30115. Please help.\n\nTatenda"),
            ("out", "Hi Tatenda,\n\nThank you for your message. A colleague will reply within "
                    f"one business day.\n\n{SIGN_OFF}"),
        ],
    ),
    (
        "demo-thread-5", "nyasha.gumbo@gmail.com", "Mhoro, nguva yekuendesa",
        "delivery", "answered", None, 5,
        [
            ("in", "Mhoro,\n\nKana ndikaodha kit nhasi, inosvika riini kuGweru?\n\nNyasha"),
            ("out", "Mhoro Nyasha,\n\nKuGweru tinotumira nekosi, uye zvinotora mazuva 3 kusvika "
                    "ku5 ebhizinesi kubva pazuva rekubhadhara kwaonekwa.\n\n" + SIGN_OFF),
        ],
    ),
    (
        "demo-thread-6", "farai.mutasa@gmail.com", "Wardrobe colours",
        None, "open", None, 1,
        [
            ("in", "Hi,\n\nWhich colours does the MF-W3 wardrobe come in?\n\nFarai"),
        ],
    ),
]

# Events that are not tied to a ticket above.
EXTRA_EVENTS = [
    ("demo-msg-skipped", "skipped", None, 40),
    ("demo-msg-failed", "failed", "OpenAI request timed out", 12),
]


def seed_users() -> None:
    if not settings.demo_password:
        print("users: DEMO_PASSWORD not set, no demo users")
        return
    password_hash = hash_password(settings.demo_password)
    for email, name, role in USERS:
        if user_repository.get_by_email(email):
            print(f"users: {email} already exists")
            continue
        user_repository.create(email, name, password_hash, role)
        print(f"users: created {role} {email}")


def seed_conversations() -> None:
    created = 0
    with connect() as conn:
        for thread, customer, subject, category, status, action, hours, messages in TICKETS:
            start = NOW - timedelta(hours=hours)
            row = conn.execute(
                """
                insert into tickets (gmail_thread_id, customer_email, subject, category, status,
                                     proposed_action, created_at, updated_at)
                values (%s, %s, %s, %s, %s, %s, %s, %s)
                on conflict (gmail_thread_id) do nothing
                returning id
                """,
                (thread, customer, subject, category, status, action, start,
                 start + timedelta(minutes=len(messages))),
            ).fetchone()
            if row is None:
                continue
            created += 1
            for number, (direction, body) in enumerate(messages, start=1):
                message_id = f"{thread}-msg-{number}"
                sent = start + timedelta(minutes=number - 1)
                sender = customer if direction == "in" else settings.company_name
                conn.execute(
                    """
                    insert into messages (ticket_id, gmail_message_id, direction, from_address,
                                          body, created_at)
                    values (%s, %s, %s, %s, %s, %s)
                    on conflict (gmail_message_id) do nothing
                    """,
                    (row["id"], message_id, direction, sender, body, sent),
                )
                if direction == "in":
                    event_status = "processing" if status == "open" else "processed"
                    conn.execute(
                        """
                        insert into events (gmail_message_id, status, created_at, processed_at)
                        values (%s, %s, %s, %s)
                        on conflict (gmail_message_id) do nothing
                        """,
                        (message_id, event_status, sent,
                         None if event_status == "processing" else sent + timedelta(seconds=20)),
                    )
        for message_id, status, error, hours in EXTRA_EVENTS:
            when = NOW - timedelta(hours=hours)
            conn.execute(
                """
                insert into events (gmail_message_id, status, attempts, error, created_at,
                                    processed_at)
                values (%s, %s, %s, %s, %s, %s)
                on conflict (gmail_message_id) do nothing
                """,
                (message_id, status, 3 if status == "failed" else 1, error, when, when),
            )
    print(f"demo data: {created} new tickets" if created else "demo data: already there")



# ---------- generated history for the analytics dashboard ----------
# About 80 tickets over the last 60 days. A fixed random seed makes every database get the
# same story; ids demo-gen-001... are inserted once, like the hand-written tickets above.
TEMPLATES = {
    "solar-kits": [
        ("Which kit for my house?", "Hi, which solar kit runs lights in 3 rooms and a TV?",
         "The SK-Home runs 6 bulbs and a TV up to 32 inches for about 5 hours.", None),
        ("Lights going off early", "My kit's lights only last 2 hours now.",
         "Most short nights come from the panel not getting enough sun. Please do the charge check.", None),
        ("Bulb missing", "My kit came with one bulb missing. Order ML-{order}.",
         None, "deliver-part"),
        ("Battery still not lasting", "I did the charge check and the lights still last 2 hours. Order ML-{order}.",
         None, "replace-battery"),
        ("Panel direction", "Which way should the panel face?",
         "Face it north, tilted at about 20 degrees, with no shade from 9 am to 3 pm.", None),
    ],
    "furniture": [
        ("Cam locks", "How do the cam locks work on the wardrobe?",
         "The arrow points at the cam bolt hole. Turn clockwise about half a turn.", None),
        ("Cracked panel", "Panel 4 of my wardrobe arrived cracked. Order ML-{order}.",
         None, "deliver-panels"),
        ("Missing hinges", "There are no hinges in the box. Order ML-{order}.",
         None, "deliver-hardware-kit"),
        ("Wrong colour", "I ordered mukwa and got white. Order ML-{order}.",
         None, "exchange"),
        ("Assembly time", "How long does the MF-W2 take to build?",
         "45 to 90 minutes with two people.", None),
    ],
    "orders-and-payments": [
        ("EcoCash payment", "Can I pay with EcoCash?",
         "Yes. We take EcoCash, InnBucks, OneMoney, ZIPIT, bank transfer and cards.", None),
        ("ZiG prices", "Which rate do you use for ZiG?",
         "ZiG prices use our shop rate, set each morning and shown on the website.", None),
        ("Lay-by", "Do you do lay-by?",
         "Yes, on items over USD 100: a 30% deposit, then the rest within 60 days.", None),
        ("Charged twice", "EcoCash took the money twice for order ML-{order}.", None, None),
    ],
    "delivery": [
        ("Delivery to Mutare", "How long is delivery to Mutare?",
         "Mutare is 3 to 5 business days by courier.", None),
        ("Where is my order?", "My order ML-{order} has not arrived yet.", None, None),
        ("Free delivery", "Is delivery free in Harare?",
         "Yes, in Harare, Chitungwiza and Bulawayo on orders over USD 100.", None),
    ],
    "returns-and-warranty": [
        ("Return an item", "Can I return a bookcase I haven't opened?",
         "Yes, within 7 days of delivery, unused and in the original box.", None),
        ("Refund please", "I want my money back for order ML-{order}.", None, None),
        ("Battery warranty", "How long is the battery warranty?",
         "2 years on the battery, the control unit and the inverter.", None),
    ],
    None: [
        ("Job application", "Are you hiring delivery drivers?", None, None),
    ],
}
CATEGORY_WEIGHTS = {"solar-kits": 34, "furniture": 26, "orders-and-payments": 16, "delivery": 12,
                    "returns-and-warranty": 9, None: 3}
FIRST_NAMES = ["Tendai", "Rudo", "Chipo", "Farai", "Nyasha", "Tatenda", "Kuda", "Rumbi", "Simba",
               "Tafadzwa", "Blessing", "Memory", "Tinashe", "Ruvimbo", "Sipho", "Thandeka", "Lindiwe",
               "Takudzwa", "Shamiso", "Munashe", "Ropafadzo", "Vimbai", "Nkosi", "Zodwa"]
LAST_NAMES = ["Moyo", "Ncube", "Sibanda", "Dube", "Chikore", "Mutasa", "Banda", "Gumbo", "Zhou",
              "Nyathi", "Mhlanga", "Chirwa", "Mpofu", "Ndlovu", "Shumba", "Marufu"]
# Harare hour of day -> weight (people write in the morning and the evening).
HOUR_WEIGHTS = [1, 0, 0, 0, 0, 1, 3, 6, 8, 8, 7, 6, 6, 5, 5, 5, 6, 7, 9, 10, 9, 7, 4, 2]
HARARE = timedelta(hours=2)


def seed_history(admin_id: int | None, agent_id: int | None) -> None:
    import random

    rng = random.Random(2026)
    colleagues = [uid for uid in (admin_id, agent_id) if uid] or [None]
    customers = [f"{rng.choice(FIRST_NAMES).lower()}.{rng.choice(LAST_NAMES).lower()}@gmail.com"
                 for _ in range(30)]
    categories = list(CATEGORY_WEIGHTS)
    created = 0
    with connect() as conn:
        for number in range(1, 81):
            thread = f"demo-gen-{number:03d}"
            category = rng.choices(categories, weights=list(CATEGORY_WEIGHTS.values()))[0]
            subject, question, answer, action = rng.choice(TEMPLATES[category])
            question = question.format(order=rng.randint(20000, 34999))
            customer = rng.choice(customers)
            days_ago = int(rng.triangular(0, 60, 4))  # more recent days are busier
            hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
            local = (NOW + HARARE).replace(hour=hour, minute=rng.randint(0, 59), second=0, microsecond=0)
            start = local - timedelta(days=days_ago) - HARARE
            if start > NOW:
                start -= timedelta(days=1)
            bot_reply_at = start + timedelta(minutes=rng.uniform(0.5, 6))

            if answer is not None:
                status, proposed, closed_at = "answered", None, None
                bot_text = f"Hi,\n\n{answer}\n\n{SIGN_OFF}"
            else:
                proposed = action
                bot_text = ("Hi,\n\nThank you for your message. A colleague will reply within one "
                            f"business day.\n\n{SIGN_OFF}")
                # Older escalations are mostly closed by now; recent ones still wait.
                status = "closed" if days_ago > 3 and rng.random() < 0.85 else "escalated"
                closed_at = bot_reply_at + timedelta(hours=rng.uniform(1.5, 30)) if status == "closed" else None
                if closed_at and closed_at > NOW:
                    status, closed_at = "escalated", None
            if days_ago == 0 and rng.random() < 0.3:
                status, proposed, closed_at = "open", None, None
            closer = rng.choice(colleagues) if status == "closed" else None
            updated = closed_at or (start if status == "open" else bot_reply_at)

            row = conn.execute(
                """
                insert into tickets (gmail_thread_id, customer_email, subject, category, status,
                                     proposed_action, created_at, updated_at, closed_at, closed_by)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                on conflict (gmail_thread_id) do nothing
                returning id
                """,
                (thread, customer, subject, category, status, proposed, start, updated, closed_at, closer),
            ).fetchone()
            if row is None:
                continue
            created += 1
            name = customer.split(".")[0].title()
            messages = [("in", f"{question}\n\n{name}", start, None, customer)]
            if status != "open":
                messages.append(("out", bot_text, bot_reply_at, None, settings.company_name))
            if status == "closed":
                messages.append(("out", f"Hi {name},\n\nThanks for your patience. This is sorted now; "
                                 f"we have arranged the next step and will keep you posted.\n\n{SIGN_OFF}",
                                 closed_at, closer, settings.company_name))
            for index, (direction, body, at, by, sender) in enumerate(messages, start=1):
                message_id = f"{thread}-msg-{index}"
                conn.execute(
                    """
                    insert into messages (ticket_id, gmail_message_id, direction, from_address, body,
                                          sent_by, created_at)
                    values (%s, %s, %s, %s, %s, %s, %s)
                    on conflict (gmail_message_id) do nothing
                    """,
                    (row["id"], message_id, direction, sender, body, by, at),
                )
                if direction == "in":
                    event_status = "processing" if status == "open" else "processed"
                    conn.execute(
                        """
                        insert into events (gmail_message_id, status, created_at, processed_at)
                        values (%s, %s, %s, %s)
                        on conflict (gmail_message_id) do nothing
                        """,
                        (message_id, event_status, at, None if status == "open" else bot_reply_at),
                    )
        # A few emails that were skipped (auto-replies) or failed.
        for number in range(1, 9):
            at = NOW - timedelta(days=rng.uniform(0, 45))
            failed = number % 4 == 0
            conn.execute(
                """
                insert into events (gmail_message_id, status, attempts, error, created_at, processed_at)
                values (%s, %s, %s, %s, %s, %s)
                on conflict (gmail_message_id) do nothing
                """,
                (f"demo-gen-event-{number}", "failed" if failed else "skipped", 3 if failed else 1,
                 "OpenAI request timed out" if failed else None, at, at + timedelta(seconds=30)),
            )
    print(f"demo history: {created} new tickets" if created else "demo history: already there")


def stamp_escalations() -> None:
    """The pickup clock starts when a ticket is escalated: the escalation holding reply."""
    with connect() as conn:
        conn.execute(
            """
            update tickets t set escalated_at = coalesce(
              (select min(m.created_at) from messages m where m.ticket_id = t.id and m.direction = 'out'),
              t.updated_at)
            where t.gmail_thread_id like 'demo-%' and t.escalated_at is null
              and t.status in ('escalated', 'closed')
              -- auto-closed after the assistant's answer: never went to a colleague
              and t.closed_reason is distinct from 'expired'
            """
        )


if __name__ == "__main__":
    seed_users()
    seed_conversations()
    admin = user_repository.get_by_email(USERS[0][0])
    agent = user_repository.get_by_email(USERS[1][0])
    seed_history(admin and admin["id"], agent and agent["id"])
    stamp_escalations()
