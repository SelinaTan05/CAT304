"""Backfill dashboard category metadata as the database owner after migration.

Requires CG_DSN (owner) and CG_KEY (the existing evidence key). No evidence text
is printed or copied to the category column.
"""
import os

from classguard.secure import Store


def main():
    store = Store(os.environ["CG_DSN"], os.environ["CG_KEY"])
    count = 0
    try:
        after = 0
        while True:
            with store._tx() as db:
                rows = db.execute("""SELECT id,event_id,details FROM cg_notes
                    WHERE id > %s AND category='Uncategorised' ORDER BY id LIMIT 100""",
                    (after,)).fetchall()
                for row in rows:
                    details = store._public(dict(row))
                    category = details.get("category")
                    if isinstance(category, str) and category != "Uncategorised":
                        db.execute("UPDATE cg_notes SET category=%s WHERE id=%s",
                                   (category[:100], row["id"]))
                        count += 1
                if not rows:
                    break
                after = rows[-1]["id"]
        print(f"Updated category metadata for {count} incidents.")
    finally:
        store.close()


if __name__ == "__main__":
    main()
