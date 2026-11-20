"""
restore.py - rebuild db/punjab_agri.db from the committed SQL dump (or any dump you name).

    python db/restore.py                          # from db/dump/punjab_agri_dump.sql
    python db/restore.py --dump backups/2026-11-01.sql --force

Back up first with `python db/make_dump.py`. --force replaces an existing database
(the old file is kept as punjab_agri.db.bak).
"""
import argparse
import os
import shutil
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "db", "punjab_agri.db")
DUMP_PATH = os.path.join(ROOT, "db", "dump", "punjab_agri_dump.sql")


def restore(dump: str = DUMP_PATH, db: str = DB_PATH, force: bool = False) -> int:
    if os.path.exists(db):
        if not force:
            print(f"{db} already exists; pass --force to replace it.")
            return 1
        shutil.copy2(db, db + ".bak")
        os.remove(db)
    with open(dump, encoding="utf-8") as handle:
        script = handle.read()
    conn = sqlite3.connect(db)
    conn.executescript(script)
    conn.commit()
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("lgd_locations", "extracted_records", "rag_chunks")}
    conn.close()
    print(f"Restored {db}: " + ", ".join(f"{t} {n:,}" for t, n in counts.items()))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--dump", default=DUMP_PATH)
    parser.add_argument("--db", default=DB_PATH)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    sys.exit(restore(args.dump, args.db, args.force))
