#!/usr/bin/env python3
"""Load data/*.csv straight into a Strapi SQLite or PostgreSQL database.

Usage: python3 scripts/import_csv.py [--client sqlite|postgres] [--db .tmp/data.db] [--replace]

Stop Strapi first. Without --replace the script aborts if the tables already
contain rows. Runs in a single transaction, so a failure changes nothing.
"""
import argparse
import ast
import csv
import json
import os
import secrets
import sqlite3
import string
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALE = "en"
ALPHABET = string.ascii_lowercase + string.digits


def load_database_env():
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    try:
        from dotenv.parser import parse_stream
    except ImportError as exc:
        raise SystemExit(
            "Reading .env requires python-dotenv; install scripts/requirements-import.txt"
        ) from exc

    with env_file.open(encoding="utf-8") as file:
        bindings = list(parse_stream(file))
    for binding in bindings:
        if binding.error:
            raise ValueError(f"Invalid .env syntax at line {binding.original.line}")
    for binding in bindings:
        if binding.key and binding.value is not None and (
            binding.key.startswith("DATABASE_") or binding.key.startswith("PG")
        ):
            os.environ.setdefault(binding.key, binding.value)


def env_bool(name, default):
    value = os.getenv(name, default).lower()
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false")
    return value == "true"


def connect(client, db):
    if client == "sqlite":
        return sqlite3.connect(db)

    try:
        import psycopg
    except ImportError as exc:
        raise SystemExit(
            "PostgreSQL requires psycopg; install scripts/requirements-import.txt"
        ) from exc

    options = {}
    if "DATABASE_SSL" in os.environ:
        if env_bool("DATABASE_SSL", "false"):
            verify = env_bool("DATABASE_SSL_REJECT_UNAUTHORIZED", "true")
            options["sslmode"] = "verify-full" if verify else "require"
        else:
            options["sslmode"] = "disable"
    if os.getenv("DATABASE_URL"):
        return psycopg.connect(os.environ["DATABASE_URL"], **options)
    return psycopg.connect(
        host=os.getenv("DATABASE_HOST", "localhost"),
        port=os.getenv("DATABASE_PORT", "5432"),
        dbname=os.getenv("DATABASE_NAME", "strapi"),
        user=os.getenv("DATABASE_USERNAME", "strapi"),
        password=os.getenv("DATABASE_PASSWORD", "strapi"),
        **options,
    )


def quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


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


def insert(cur, table, rows, client):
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
        cols = ", ".join(quote(c) for c in data)
        marks = ", ".join(("?" if client == "sqlite" else "%s") for _ in data)
        returning = "" if client == "sqlite" else ' RETURNING "id"'
        cur.execute(f"INSERT INTO {quote(table)} ({cols}) VALUES ({marks}){returning}", list(data.values()))
        ids.append(cur.lastrowid if client == "sqlite" else cur.fetchone()[0])
    return ids


def link(cur, table, owner_col, owner_ids, affiliation_ids, client):
    """Fill a oneToMany join table; *_ord is the 1-based position within each owner."""
    counts = {}
    for owner_id, aff_id in zip(owner_ids, affiliation_ids):
        counts[owner_id] = counts.get(owner_id, 0) + 1
        mark = "?" if client == "sqlite" else "%s"
        cur.execute(
            f'INSERT INTO {quote(table)} ({quote(owner_col)}, "affiliation_id", "affiliation_ord") '
            f"VALUES ({mark}, {mark}, {mark})",
            (owner_id, aff_id, float(counts[owner_id])),
        )


def link_many(cur, table, source_ids, person_ids, client):
    """Fill the sources<->people manyToMany join table; each *_ord is the 1-based position within the other side."""
    per_source, per_person = {}, {}
    for source_id, person_id in zip(source_ids, person_ids):
        per_source[source_id] = per_source.get(source_id, 0) + 1
        per_person[person_id] = per_person.get(person_id, 0) + 1
        mark = "?" if client == "sqlite" else "%s"
        cur.execute(
            f'INSERT INTO {quote(table)} ("source_id", "person_id", "person_ord", "source_ord") '
            f"VALUES ({mark}, {mark}, {mark}, {mark})",
            (source_id, person_id, float(per_source[source_id]), float(per_person[person_id])),
        )


def main():
    load_database_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--client", choices=("sqlite", "postgres"),
                    default=os.getenv("DATABASE_CLIENT", "sqlite"),
                    help="database type (default: DATABASE_CLIENT or sqlite)")
    ap.add_argument("--db", default=str(ROOT / os.getenv("DATABASE_FILENAME", ".tmp/data.db")),
                    help="SQLite database file (default: DATABASE_FILENAME or .tmp/data.db)")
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
            "title": blank_to_none(r["Title"]),
            "date": to_date(r["Date"]),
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

    con = connect(args.client, args.db)
    try:
        cur = con.cursor()
        if args.client == "postgres":
            cur.execute("SELECT set_config('search_path', quote_ident(%s), true)",
                        (os.getenv("DATABASE_SCHEMA", "public"),))
        else:
            cur.execute("BEGIN")
        tables = ("sources_people_lnk", "people_affiliations_lnk", "institutions_affiliated_people_lnk",
                  "affiliations", "institutions", "sources", "people")
        for table in tables:
            cur.execute(f"SELECT COUNT(*) FROM {quote(table)}")
            n = cur.fetchone()[0]
            if n and not args.replace:
                sys.exit(f"`{table}` already has {n} rows; use --replace to overwrite")
            if n:
                cur.execute(f"DELETE FROM {quote(table)}")

        person_pk = dict(zip((p["uuid"] for p in people), insert(cur, "people", people, args.client)))
        inst_pk = dict(zip((i["uuid"] for i in institutions), insert(cur, "institutions", institutions, args.client)))
        aff_pks = insert(cur, "affiliations", affiliations, args.client)
        link(cur, "people_affiliations_lnk", "person_id",
             [person_pk[a["person_uuid"]] for a in affiliations], aff_pks, args.client)
        link(cur, "institutions_affiliated_people_lnk", "institution_id",
             [inst_pk[a["institution_uuid"]] for a in affiliations], aff_pks, args.client)
        source_pk = dict(zip((x["uuid"] for x in sources), insert(cur, "sources", sources, args.client)))
        link_many(cur, "sources_people_lnk",
                  [source_pk[sv] for sv, _ in attestations],
                  [person_pk[pv] for _, pv in attestations], args.client)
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
