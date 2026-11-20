"""make_dump.py - writes db/dump/punjab_agri_dump.sql (schema + lgd_locations + extracted_records).

    python db/make_dump.py
    sqlite3 restored.db < db/dump/punjab_agri_dump.sql      # loads without errors

rag_chunks (retrieval text) is rebuilt by `python run.py` and is left out to keep the dump small.
"""
import os
import sqlite3

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SOURCE, TARGET = os.path.join(ROOT, "db", "punjab_agri.db"), os.path.join(ROOT, "db", "dump", "punjab_agri_dump.sql")


def quote(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def main() -> None:
    conn = sqlite3.connect(SOURCE)
    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, "w", encoding="utf-8", newline="\n") as out:
        out.write(open(os.path.join(ROOT, "db", "schema.sql"), encoding="utf-8").read())
        out.write("\nBEGIN TRANSACTION;\n")
        for table in ("lgd_locations", "extracted_records"):
            columns = [c[1] for c in conn.execute(f"PRAGMA table_info({table})")]
            for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1"):
                out.write(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(quote(v) for v in row)});\n")
        out.write("COMMIT;\n")
    rows = conn.execute("SELECT COUNT(*) FROM extracted_records").fetchone()[0]
    print(f"Wrote {TARGET} ({rows} records, {os.path.getsize(TARGET) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
