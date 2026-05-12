import sqlite3
import os
import json

db = os.path.expanduser("~/.claude-mem/chroma/chroma.sqlite3")
c = sqlite3.connect(db)
cur = c.cursor()

print("--- tables ---")
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
for t in tables:
    print(t)

print()
print("--- collections (full) ---")
cur.execute("PRAGMA table_info(collections)")
cols = [r[1] for r in cur.fetchall()]
print("cols:", cols)
for r in cur.execute("SELECT * FROM collections").fetchall():
    print(r)

print()
print("--- segments ---")
cur.execute("PRAGMA table_info(segments)")
seg_cols = [r[1] for r in cur.fetchall()]
print("cols:", seg_cols)
for r in cur.execute("SELECT * FROM segments").fetchall():
    print(r)

print()
print("--- collection_metadata ---")
if 'collection_metadata' in tables:
    for r in cur.execute("SELECT * FROM collection_metadata").fetchall():
        print(r)
