"""Does Auto Ontology still hold the certified KPI definitions?

The bootstrap registers every certified KPI in semantic-packs/ as a SQL attribute
in Auto Ontology, so that agents asking questions retrieve the certified SQL.
After that the two can drift apart: someone edits an attribute in the web UI, or
a pack changes and the attribute still holds the old SQL (the bootstrap never
overwrites an attribute that exists). This compares each certified KPI with the
attribute of the same name and fails on any difference. When the SQL differs it
runs both on the warehouse, as its read-only role, and says whether the numbers
differ today, and who last changed the attribute.

    python tools/ontology.py verify

Needs the running stack (it signs in to Auto Ontology as the bootstrap admin, to
read) and the warehouse. Run through the tools container:
    .\\scripts\\verify_ontology.ps1
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bootstrap  # noqa: E402
import packs  # noqa: E402


def normalised(sql: str) -> str:
    return re.sub(r"\s+", " ", str(sql or "")).strip().rstrip(";").strip()


def outcome(conn: Any, sql: str) -> list[dict[str, Any]] | str:
    try:
        return packs.run(conn, sql)
    except Exception as exc:   # noqa: BLE001 - shown, not raised: the other query may still run
        return f"does not run ({str(exc).splitlines()[0] if str(exc) else type(exc).__name__})"


def verify() -> int:
    failures = checked = 0
    bootstrap.wait_for_app()
    with bootstrap.client() as admin, packs.connect(live=True) as conn:
        if not bootstrap.sign_in(admin, os.environ["AUTO_ONTOLOGY_ADMIN_EMAIL"], os.environ["AUTO_ONTOLOGY_ADMIN_PASSWORD"]):
            raise SystemExit("ontology: admin sign-in failed. Do the admin credentials in .env match the running stack?")
        by_table = bootstrap.terms_by_table(admin)
        attributes: dict[str, list[dict[str, Any]]] = {}
        for path in sorted(packs.PACK_DIR.glob("*.yaml")):
            pack = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            tables = {e["name"]: e["table"] for e in pack.get("entities", [])}
            print(f"\n{path.name}  ({pack.get('domain')})")
            for metric in pack.get("metrics", []):
                checked += 1
                name, table = metric["name"], tables.get(metric["term"], "")
                term = by_table.get(table)
                if not term:
                    failures += 1
                    print(f"  FAIL  {name}: no compiled term represents {table or metric['term']} (is the ontology compiled?)")
                    continue
                if term["id"] not in attributes:
                    listed = bootstrap.check(admin.get(f"/api/terms/{term['id']}/sql-attributes", params={"limit": 100}),
                                             "listing SQL attributes")
                    attributes[term["id"]] = listed.get("data", [])
                held = next((a for a in attributes[term["id"]] if str(a.get("name", "")).lower() == name.lower()), None)
                if held is None:
                    failures += 1
                    print(f"  FAIL  {name}: not registered under term '{term.get('name')}'. Run .\\scripts\\bootstrap.ps1")
                    continue
                expression = str(held.get("expression") or held.get("sql") or "")
                if normalised(expression) == normalised(metric["sql"]):
                    print(f"  ok    {name}")
                    continue
                failures += 1
                changed = (f"last changed {held['modified']} by user {held.get('modified_by')}" if held.get("modified")
                           else f"registered {held.get('created')}, not changed since")
                certified, theirs = outcome(conn, metric["sql"]), outcome(conn, expression)
                if isinstance(certified, list) and isinstance(theirs, list) and packs.rows_equal(theirs, certified):
                    today = "same result on today's data, but a different definition"
                else:
                    shown = lambda r: r if isinstance(r, str) else packs.flow(r[:3])  # noqa: E731
                    today = f"Auto Ontology's SQL gives {shown(theirs)}; the certified SQL gives {shown(certified)}"
                print(f"  FAIL  {name}: the SQL Auto Ontology holds is not the certified SQL ({changed})\n"
                      f"          {today}")
    if not checked:
        print(f"No packs in {packs.PACK_DIR}.")
        return 1
    print(f"\n{'FAILED: ' + str(failures) + ' definition(s) drifted or missing' if failures else 'Auto Ontology holds every certified KPI as certified.'}")
    if failures:
        print("To repair one: delete the attribute in the web UI (Glossary, the term, SQL attributes), "
              "then run .\\scripts\\bootstrap.ps1, which registers the certified SQL again.")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify", help="compare each certified KPI with the attribute Auto Ontology holds")
    parser.parse_args()
    return verify()


if __name__ == "__main__":
    sys.exit(main())
