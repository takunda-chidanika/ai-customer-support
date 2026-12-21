"""Apply the SQL files in migrations/ that the database hasn't seen yet, in name order.

Run: uv run python -m scripts.migrate
Each file runs in its own transaction and is recorded in schema_migrations, so running this
again only applies new files.
"""

from pathlib import Path

from app.repository.database import connect

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def main() -> None:
    with connect() as conn:
        conn.execute(
            """
            create table if not exists schema_migrations (
              version text primary key,
              applied_at timestamptz not null default now()
            )
            """
        )
        applied = {row["version"] for row in conn.execute("select version from schema_migrations")}
        pending = [path for path in sorted(MIGRATIONS.glob("*.sql")) if path.stem not in applied]
        for path in pending:
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute("insert into schema_migrations (version) values (%s)", (path.stem,))
            print(f"applied: {path.name}")
        print(f"{len(pending)} applied, {len(applied)} already up to date")


if __name__ == "__main__":
    main()
