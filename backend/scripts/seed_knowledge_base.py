"""Load the knowledge base from resources/knowledge_base/*.md (one entry per ## heading).

    uv run python -m scripts.seed_knowledge_base           # only when the table is empty
    uv run python -m scripts.seed_knowledge_base --sync    # make the table match the files

docker compose runs the first form on every `up`, so entries added, edited or deleted in the
dashboard are kept. --sync makes the files win: it overwrites changed entries and removes
entries whose file or heading is gone (for example after a product change).
"""

import argparse
from pathlib import Path

from app.repository.database import connect

KNOWLEDGE_BASE = Path(__file__).resolve().parents[1] / "resources" / "knowledge_base"


def parse(path: Path) -> list[tuple[str, str, str]]:
    """Split a section file into (section, title, content) rows, one per ## heading."""
    entries = []
    for block in path.read_text(encoding="utf-8").split("\n## ")[1:]:
        title, _, content = block.partition("\n")
        entries.append((path.stem, title.strip(), content.strip()))
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the knowledge base from the Markdown files.")
    parser.add_argument("--sync", action="store_true", help="overwrite and remove entries so the table matches the files")
    sync = parser.parse_args().sync

    with connect() as conn:
        existing = conn.execute("select count(*) as n from knowledge_base").fetchone()["n"]
        if existing and not sync:
            print(f"knowledge base: {existing} entries already, left as they are (use --sync to reload)")
            return

        kept: set[tuple[str, str]] = set()
        for path in sorted(KNOWLEDGE_BASE.glob("*.md")):
            rows = parse(path)
            for section, title, content in rows:
                conn.execute(
                    """
                    insert into knowledge_base (section, title, content) values (%s, %s, %s)
                    on conflict (section, title) do update
                      set content = excluded.content, updated_at = now()
                    """,
                    (section, title, content),
                )
                kept.add((section, title))
            print(f"{path.stem}: {len(rows)} entries")

        stale = [
            row for row in conn.execute("select id, section, title from knowledge_base").fetchall()
            if (row["section"], row["title"]) not in kept
        ]
        for row in stale:
            conn.execute("delete from knowledge_base where id = %s", (row["id"],))
            print(f"removed: {row['section']} / {row['title']}")


if __name__ == "__main__":
    main()
