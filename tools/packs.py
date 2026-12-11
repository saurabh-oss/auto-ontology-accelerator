"""Verify the certified KPI packs against the warehouse.

For every metric in semantic-packs/*.yaml this runs the certified SQL and checks
the result against the pack's golden value, then runs each documented "trap"
query and checks that it really does give a different (wrong) answer. It needs
only the warehouse - no NVIDIA key and no compiled ontology - so it is the
fastest proof that a KPI definition means what it says.

    python tools/packs.py verify            # exit 1 on any drift
    python tools/packs.py verify --write    # record current results as golden

Run through the tools container:  .\\scripts\\verify_packs.ps1
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import yaml

PACK_DIR = Path(os.environ.get("AOA_CONTENT") or Path(__file__).resolve().parents[1]) / "semantic-packs"


def connect() -> psycopg.Connection:
    return psycopg.connect(
        host=os.environ.get("PGHOST", "postgres"),
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("AOA_DW_DATABASE", "enterprise_dw"),
        user=os.environ.get("AOA_DW_READER_USER", "aoa_reader"),
        password=os.environ["AOA_DW_READER_PASSWORD"],
        autocommit=True,
    )


def plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else round(float(value), 4)
    if isinstance(value, float):
        return round(value, 4)
    return value


def run(conn: psycopg.Connection, sql: str) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql)
        columns = [c.name for c in cur.description or []]
        return [{k: plain(v) for k, v in zip(columns, row)} for row in cur.fetchall()]


def same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(float(a) - float(b)) <= 1e-4 * max(1.0, abs(float(a)), abs(float(b)))
    return a == b


def rows_equal(actual: list[dict[str, Any]], expected: list[dict[str, Any]]) -> bool:
    return len(actual) == len(expected) and all(
        set(a) == set(e) and all(same(a[k], e[k]) for k in e) for a, e in zip(actual, expected)
    )


def flow(value: Any) -> str:
    return yaml.safe_dump(value, default_flow_style=True, width=10_000, sort_keys=False).strip()


def rewrite_golden(path: Path, results: dict[str, list[dict[str, Any]]]) -> None:
    """Replace golden lines in place so the pack's comments and layout survive."""
    out, current = [], None
    for line in path.read_text(encoding="utf-8").splitlines():
        name = re.match(r"^  - name: (.+)$", line)
        if name:
            current = name.group(1).strip()
        if current in results and re.match(r"^    golden: ", line):
            line = f"    golden: {flow(results[current][0] if results[current] else {})}"
        elif current in results and re.match(r"^    golden_rows: ", line):
            line = f"    golden_rows: {flow(results[current])}"
        out.append(line)
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")


def verify(write: bool) -> int:
    history_days = int(os.environ.get("AOA_DW_HISTORY_DAYS", "180"))
    failures = 0
    if not any(PACK_DIR.glob("*.yaml")):
        print(f"No packs in {PACK_DIR}.")
        return 1
    with connect() as conn:
        for path in sorted(PACK_DIR.glob("*.yaml")):
            pack = yaml.safe_load(path.read_text(encoding="utf-8"))
            comparable = pack.get("golden_for_history_days") == history_days
            print(f"\n{path.name}  ({pack.get('domain')})")
            if not comparable:
                print(f"  note: goldens were recorded for {pack.get('golden_for_history_days')} days of history, "
                      f"warehouse has {history_days}; checking that SQL runs and traps differ only")
            results: dict[str, list[dict[str, Any]]] = {}
            for metric in pack.get("metrics", []):
                name = metric["name"]
                try:
                    actual = run(conn, metric["sql"])
                except psycopg.Error as exc:
                    failures += 1
                    print(f"  FAIL  {name}: certified SQL does not run: {str(exc).splitlines()[0]}")
                    continue
                results[name] = actual
                expected = metric["golden_rows"] if "golden_rows" in metric else [metric.get("golden") or {}]
                if write or not comparable:
                    shown = actual if "golden_rows" in metric else (actual[0] if actual else {})
                    print(f"  {'SET ' if write else 'RUN '}  {name}: {flow(shown)}")
                elif rows_equal(actual, expected):
                    print(f"  ok    {name}")
                else:
                    failures += 1
                    print(f"  FAIL  {name}: semantic drift\n          expected {flow(expected)}\n          actual   {flow(actual)}")

                for trap in metric.get("traps", []):
                    try:
                        wrong = run(conn, trap["sql"])
                        right = run(conn, trap["compare_to"]) if trap.get("compare_to") else actual
                    except psycopg.Error as exc:
                        failures += 1
                        print(f"  FAIL  trap '{trap['name']}': does not run: {str(exc).splitlines()[0]}")
                        continue
                    if rows_equal(wrong, right):
                        failures += 1
                        print(f"  FAIL  trap '{trap['name']}': gives the SAME answer as the certified SQL, so it is not a trap")
                    else:
                        print(f"  ok    trap: {trap['name']}  ->  {flow(wrong[0] if wrong else {})}  (certified: {flow(right[0] if right else {})})")
            if write:
                rewrite_golden(path, results)
                print(f"  wrote golden values to {path.name}")
    print(f"\n{'FAILED: ' + str(failures) + ' problem(s)' if failures else 'All certified KPIs verified.'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    v = sub.add_parser("verify", help="run certified SQL and traps against the warehouse")
    v.add_argument("--write", action="store_true", help="record current results as the golden values")
    args = parser.parse_args()
    return verify(args.write)


if __name__ == "__main__":
    sys.exit(main())
