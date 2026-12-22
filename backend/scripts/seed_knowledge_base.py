"""Load the knowledge base from resources/knowledge_base/*.md (one entry per ## heading).

    uv run python -m scripts.seed_knowledge_base           # add entries never loaded before
    uv run python -m scripts.seed_knowledge_base --sync    # make the table match the files

docker compose runs the first form on every `up`: entries new in the files are added, and
entries added, edited or deleted in the dashboard are kept (knowledge_base_seeded remembers
what was loaded, so a deleted entry stays deleted). --sync makes the files win: it overwrites
changed entries and removes entries whose file or heading is gone (for example after a product
change), including ones added in the dashboard.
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

    files = [row for path in sorted(KNOWLEDGE_BASE.glob("*.md")) for row in parse(path)]

    with connect() as conn:
        if not sync:
            added = add_new(conn, files)
            print(f"knowledge base: {added} new entries added from the files" if added
                  else "knowledge base: nothing new in the files (use --sync to reload)")
            return

        kept: set[tuple[str, str]] = set()
        for section, title, content in files:
            conn.execute(
                """
                insert into knowledge_base (section, title, content) values (%s, %s, %s)
                on conflict (section, title) do update
                  set content = excluded.content, updated_at = now()
                """,
                (section, title, content),
            )
            _record(conn, section, title)
            kept.add((section, title))
        print(f"knowledge base: {len(files)} entries loaded")

        stale = [
            row for row in conn.execute("select id, section, title from knowledge_base").fetchall()
            if (row["section"], row["title"]) not in kept
        ]
        for row in stale:
            conn.execute("delete from knowledge_base where id = %s", (row["id"],))
            print(f"removed: {row['section']} / {row['title']}")


def add_new(conn, files: list[tuple[str, str, str]]) -> int:
    """Insert file entries that were never loaded before; leave everything else alone."""
    seeded = {(r["section"], r["title"]) for r in conn.execute("select section, title from knowledge_base_seeded")}
    added = 0
    for section, title, content in files:
        if (section, title) in seeded:
            continue
        row = conn.execute(
            "insert into knowledge_base (section, title, content) values (%s, %s, %s) "
            "on conflict (section, title) do nothing returning id",
            (section, title, content),
        ).fetchone()
        _record(conn, section, title)
        if row:
            added += 1
            print(f"added: {section} / {title}")
    return added


def _record(conn, section: str, title: str) -> None:
    conn.execute("insert into knowledge_base_seeded (section, title) values (%s, %s) on conflict do nothing",
                 (section, title))

if __name__ == "__main__":
    main()
