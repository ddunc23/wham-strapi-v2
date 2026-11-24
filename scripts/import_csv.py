#!/usr/bin/env python3
"""Load data/*.csv straight into the Strapi SQLite database.

Usage: python3 scripts/import_csv.py [--db .tmp/data.db] [--replace]

Stop Strapi first. Without --replace the script aborts if the tables already
contain rows. Runs in a single transaction, so a failure changes nothing.
"""
import argparse
import ast
import csv
import json
import secrets
import sqlite3
import string
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALE = "en"
ALPHABET = string.ascii_lowercase + string.digits


def document_id():
    # Strapi 5 document ids: 24 chars, lowercase alphanumeric
    return "".join(secrets.choice(ALPHABET) for _ in range(24))


def read_csv(name):
    with open(ROOT / "data" / f"{name}.csv", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def blank_to_none(v):
    v = (v or "").strip()
    return v or None


def to_date(v):
    # The date columns hold bare years (e.g. "1971"); Strapi's date type needs a full date
    v = blank_to_none(v)
    if v is None:
        return None
    return f"{v}-01-01" if len(v) == 4 and v.isdigit() else v


def to_json(v):
    # attributes are Python-repr dicts (single quotes), not JSON
    v = blank_to_none(v)
    if v is None:
        return None
    try:
        return json.dumps(json.loads(v))
    except ValueError:
        return json.dumps(ast.literal_eval(v))


def to_coords(v):
    v = blank_to_none(v)
    if v is None:
        return None
    lat, lng = (float(p) for p in v.split(","))
    return json.dumps({"lat": lat, "lng": lng})


def insert(cur, table, rows):
    """Insert rows (draftAndPublish is off everywhere, so one published row each); returns ids by uuid-order."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    ids = []
    for row in rows:
        data = {
            "document_id": document_id(),
            "created_at": now,
            "updated_at": now,
            "published_at": now,
            "locale": LOCALE,
            **row,
        }
        cols = ", ".join(f"`{c}`" for c in data)
        marks = ", ".join("?" for _ in data)
        cur.execute(f"INSERT INTO `{table}` ({cols}) VALUES ({marks})", list(data.values()))
        ids.append(cur.lastrowid)
    return ids


def link(cur, table, owner_col, owner_ids, affiliation_ids):
    """Fill a oneToMany join table; *_ord is the 1-based position within each owner."""
    counts = {}
    for owner_id, aff_id in zip(owner_ids, affiliation_ids):
        counts[owner_id] = counts.get(owner_id, 0) + 1
        cur.execute(
            f"INSERT INTO `{table}` (`{owner_col}`, `affiliation_id`, `affiliation_ord`) VALUES (?, ?, ?)",
            (owner_id, aff_id, float(counts[owner_id])),
        )


def link_many(cur, table, source_ids, person_ids):
    """Fill the sources<->people manyToMany join table; each *_ord is the 1-based position within the other side."""
    per_source, per_person = {}, {}
    for source_id, person_id in zip(source_ids, person_ids):
        per_source[source_id] = per_source.get(source_id, 0) + 1
        per_person[person_id] = per_person.get(person_id, 0) + 1
        cur.execute(
            f"INSERT INTO `{table}` (`source_id`, `person_id`, `person_ord`, `source_ord`) VALUES (?, ?, ?, ?)",
            (source_id, person_id, float(per_source[source_id]), float(per_person[person_id])),
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / ".tmp" / "data.db"))
    ap.add_argument("--replace", action="store_true", help="delete existing rows first")
    args = ap.parse_args()

    people = [
        {
            "uuid": r["uuid"],
            "first_name": blank_to_none(r["first_name"]),
            "surname": blank_to_none(r["surname"]),
            "nee": blank_to_none(r["nee"]),
            "degrees": blank_to_none(r["degrees"]),
            "discipline": blank_to_none(r["discipline"]),
            "expertise": blank_to_none(r["expertise"]),
            "start_date": to_date(r["start_date"]),
            "start_date_qual": blank_to_none(r["start_date_qual"]),
            "end_date": to_date(r["end_date"]),
            "end_date_qual": blank_to_none(r["end_date_qual"]),
            "attributes": to_json(r["attributes"]),
        }
        for r in read_csv("people")
    ]
    institutions = [
        {
            "uuid": r["uuid"],
            "institution_name": r["institution_name"],
            "coordinate_location": to_coords(r["coordinate_location"]),
            "wikidata_url": blank_to_none(r["wikidata_url"]),
        }
        for r in read_csv("institutions")
    ]
    affiliations = [
        {
            "person_uuid": r["person_uuid"],
            "institution_uuid": r["institution_uuid"],
            "affiliation_type": r["affiliation_type"],
        }
        for r in read_csv("affiliations")
    ]

    sources = [
        {
            "uuid": r["uuid"],
            "Title": blank_to_none(r["Title"]),
            "Date": to_date(r["Date"]),
        }
        for r in read_csv("sources")
    ]
    # The join table has a unique (source, person) index, so drop repeated pairs
    attestations = list(dict.fromkeys(
        (r["source_uuid"], r["person_uuid"]) for r in read_csv("attestations")
    ))

    person_ids = {p["uuid"] for p in people}
    inst_ids = {i["uuid"] for i in institutions}
    source_ids = {s["uuid"] for s in sources}
    for a in affiliations:
        if a["person_uuid"] not in person_ids or a["institution_uuid"] not in inst_ids:
            sys.exit(f"Dangling affiliation reference: {a}")
    for source_uuid, person_uuid in attestations:
        if source_uuid not in source_ids or person_uuid not in person_ids:
            sys.exit(f"Dangling attestation reference: source {source_uuid}, person {person_uuid}")

    con = sqlite3.connect(args.db)
    try:
        cur = con.cursor()
        tables = ("sources_people_lnk", "people_affiliations_lnk", "institutions_affiliated_people_lnk",
                  "affiliations", "institutions", "sources", "people")
        for table in tables:
            n = cur.execute(f"SELECT COUNT(*) FROM `{table}`").fetchone()[0]
            if n and not args.replace:
                sys.exit(f"`{table}` already has {n} rows; use --replace to overwrite")
            if n:
                cur.execute(f"DELETE FROM `{table}`")

        person_pk = dict(zip((p["uuid"] for p in people), insert(cur, "people", people)))
        inst_pk = dict(zip((i["uuid"] for i in institutions), insert(cur, "institutions", institutions)))
        aff_pks = insert(cur, "affiliations", affiliations)
        link(cur, "people_affiliations_lnk", "person_id",
             [person_pk[a["person_uuid"]] for a in affiliations], aff_pks)
        link(cur, "institutions_affiliated_people_lnk", "institution_id",
             [inst_pk[a["institution_uuid"]] for a in affiliations], aff_pks)
        source_pk = dict(zip((x["uuid"] for x in sources), insert(cur, "sources", sources)))
        link_many(cur, "sources_people_lnk",
                  [source_pk[sv] for sv, _ in attestations],
                  [person_pk[pv] for _, pv in attestations])
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    print(f"Inserted {len(people)} people, {len(institutions)} institutions, {len(affiliations)} affiliations, "
          f"{len(sources)} sources, {len(attestations)} attestations")


if __name__ == "__main__":
    main()
