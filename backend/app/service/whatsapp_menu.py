"""The WhatsApp welcome menu: ready-made questions a customer picks after saying hello.

Defined in resources/whatsapp/menu.json. Sent as a Twilio list-picker (TWILIO_MENU_CONTENT_SID,
made by scripts/create_whatsapp_menu.py) or, without one, as a numbered text list.
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

MENU_FILE = Path(__file__).resolve().parents[2] / "resources" / "whatsapp" / "menu.json"
HUMAN = "human"

# WhatsApp list-picker limits (Twilio Content API).
MAX_ITEMS, MAX_TITLE, MAX_DESCRIPTION, MAX_BODY, MAX_ID = 10, 24, 72, 1024, 200

GREETING_WORDS = {
    "hi", "hie", "hey", "hello", "helo", "hallo", "hola", "yo", "morning", "good", "afternoon",
    "evening", "day", "there", "please", "team", "musha", "living", "sir", "madam",
    "mhoro", "mhoroi", "makadii", "makadini", "kwaziwai", "manheru", "masikati", "mangwanani",
    "sawubona", "salibonani", "lotshani", "yebo", "sawubona",
}


@dataclass(frozen=True)
class Item:
    id: str
    title: str
    description: str
    question: str | None  # None: hand to a colleague, no AI


@dataclass(frozen=True)
class Menu:
    welcome: str
    button: str
    items: tuple[Item, ...]

    def by_id(self, item_id: str) -> Item | None:
        return next((item for item in self.items if item.id == item_id), None)

    def by_number(self, text: str) -> Item | None:
        text = text.strip().rstrip(".)")
        if text.isdigit() and 1 <= int(text) <= len(self.items):
            return self.items[int(text) - 1]
        return None

    def by_title(self, text: str) -> Item | None:
        text = text.strip().lower()
        return next((item for item in self.items if item.title.lower() == text), None)

    def text(self) -> str:
        """The numbered fallback, also what the ticket page shows for the menu."""
        lines = [self.welcome, ""]
        lines += [f"{n}. {item.title}" for n, item in enumerate(self.items, 1)]
        lines += ["", "Reply with a number, or type your question."]
        return "\n".join(lines)


def parse(data: dict) -> Menu:
    items = tuple(Item(i["id"], i["title"], i["description"], i.get("question")) for i in data["items"])
    menu = Menu(data["welcome"], data["button"], items)
    problems = []
    if not 1 <= len(items) <= MAX_ITEMS:
        problems.append(f"needs 1 to {MAX_ITEMS} items")
    if len(menu.welcome) > MAX_BODY:
        problems.append(f"welcome is over {MAX_BODY} characters")
    if len({i.id for i in items}) != len(items):
        problems.append("item ids must be unique")
    for item in items:
        if not item.id or len(item.id) > MAX_ID:
            problems.append(f"{item.id!r}: bad id")
        if not item.title or len(item.title) > MAX_TITLE:
            problems.append(f"{item.id}: title must be 1 to {MAX_TITLE} characters")
        if len(item.description) > MAX_DESCRIPTION:
            problems.append(f"{item.id}: description is over {MAX_DESCRIPTION} characters")
        if item.question is None and item.id != HUMAN:
            problems.append(f"{item.id}: needs a question")
    if problems:
        raise ValueError("WhatsApp menu: " + "; ".join(problems))
    return menu


@cache
def load() -> Menu:
    return parse(json.loads(MENU_FILE.read_text(encoding="utf-8")))


def is_greeting(text: str) -> bool:
    """A short hello with nothing else: 'Hi', 'Good morning 👋', 'Mhoro', 'Sawubona'."""
    if "?" in text:
        return False
    words = re.findall(r"[a-z]+", text.lower())
    return 0 < len(words) <= 5 and all(word in GREETING_WORDS for word in words)


def choice_from(form: dict[str, str]) -> str | None:
    """The id of a tapped list item, from whichever field Twilio filled."""
    for key in ("ListId", "ButtonPayload"):
        if value := (form.get(key) or "").strip():
            return value[:MAX_ID]
    if raw := form.get("InteractiveData"):
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        found = _find_id(data)
        return found[:MAX_ID] if found else None
    return None


def _find_id(data: object) -> str | None:
    if isinstance(data, dict):
        if isinstance(data.get("id"), str):
            return data["id"]
        for value in data.values():
            if found := _find_id(value):
                return found
    elif isinstance(data, list):
        for value in data:
            if found := _find_id(value):
                return found
    return None
