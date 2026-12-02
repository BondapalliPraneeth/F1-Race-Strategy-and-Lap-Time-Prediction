"""Copy every table (and the trained model files) from one database to another, e.g. local SQLite -> Neon.

    F1_SOURCE_URL=sqlite:///data/dev.db F1_TARGET_URL=postgresql+psycopg://... python scripts/copy_db.py [--replace]

URLs are read from the environment only (they contain passwords; never pass them on the command line or commit them).
The target must already be migrated (`F1_DATABASE_URL=<target> python -m app.cli migrate`). Refuses to touch a
non-empty target unless --replace is given. Model artifacts are embedded into model_versions.artifact_blob.
"""
import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, delete, func, select, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models import Base  # noqa: E402

BATCH = 5000


def copy(source_url: str, target_url: str, replace: bool = False) -> dict[str, int]:
    src, dst = create_engine(source_url), create_engine(target_url, pool_pre_ping=True)
    tables = list(Base.metadata.sorted_tables)  # parents before children
    counts: dict[str, int] = {}
    with src.connect() as s, dst.begin() as d:
        existing = {t.name: d.scalar(select(func.count()).select_from(t)) for t in tables}
        if any(existing.values()):
            if not replace:
                raise SystemExit(f"target is not empty ({ {k: v for k, v in existing.items() if v} }); use --replace to overwrite")
            for t in reversed(tables):
                d.execute(delete(t))
        for t in tables:
            n = 0
            result = s.execute(select(t).execution_options(stream_results=True))
            cols = [c.name for c in t.columns]
            while rows := result.fetchmany(BATCH):
                batch = [dict(zip(cols, r, strict=True)) for r in rows]
                if t.name == "model_versions":
                    for row in batch:  # embed the artifact so the target does not need the file
                        p = Path(row["artifact_path"])
                        if not row.get("artifact_blob") and p.is_file():
                            row["artifact_blob"] = p.read_bytes()
                d.execute(t.insert(), batch)
                n += len(batch)
            counts[t.name] = n
        if dst.dialect.name == "postgresql":  # explicit ids were inserted: move each sequence past the max
            for t in tables:
                pk = t.primary_key.columns.values()[0]
                if pk.autoincrement and pk.type.python_type is int:
                    d.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', '{pk.name}'), "
                                   f"COALESCE((SELECT MAX({pk.name}) FROM {t.name}), 1))"))
    return counts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replace", action="store_true", help="delete existing rows in the target first")
    a = ap.parse_args()
    try:
        src, dst = os.environ["F1_SOURCE_URL"], os.environ["F1_TARGET_URL"]
    except KeyError as e:
        print(f"set {e.args[0]} in the environment", file=sys.stderr)
        return 2
    for table, n in copy(src, dst, a.replace).items():
        print(f"{table:16s} {n:>9,d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
