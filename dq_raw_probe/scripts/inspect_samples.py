#!/usr/bin/env python3
import csv
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List

import duckdb
import pandas as pd


PROBE_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROBE_ROOT / "data"


def sql_quote(path: Path) -> str:
    return str(path).replace("'", "''")


def rel(path: Path) -> str:
    return str(path.relative_to(PROBE_ROOT))


def flatten_keys(obj: Any, prefix: str = "", limit: int = 40) -> List[str]:
    keys: List[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            full = f"{prefix}.{key}" if prefix else str(key)
            keys.append(full)
            if len(keys) >= limit:
                return keys
            keys.extend(flatten_keys(value, full, limit - len(keys)))
            if len(keys) >= limit:
                return keys
    elif isinstance(obj, list) and obj:
        keys.extend(flatten_keys(obj[0], f"{prefix}[]" if prefix else "[]", limit))
    return keys[:limit]


def print_section(title: str) -> None:
    print(f"\n=== {title} ===")


def inspect_inventory(files: List[Path]) -> None:
    print_section("FILE INVENTORY")
    for path in files:
        print(f"{rel(path)} | {path.stat().st_size / 1024:.1f} KB")


def inspect_parquet(path: Path) -> None:
    con = duckdb.connect()
    print(f"\n{rel(path)}")
    print(con.execute(f"DESCRIBE SELECT * FROM read_parquet('{sql_quote(path)}')").fetchdf())
    count = con.execute(f"SELECT COUNT(*) FROM read_parquet('{sql_quote(path)}')").fetchone()[0]
    print(f"rows: {count}")
    con.close()


def inspect_csv_like(path: Path) -> None:
    print(f"\n{rel(path)}")
    suffix = path.suffix.lower()
    if suffix == ".tsv":
        df = pd.read_csv(path, sep="\t", header=None, nrows=5)
    elif suffix == ".idx":
        print(path.read_text(encoding="utf-8", errors="replace").splitlines()[:10])
        return
    else:
        df = pd.read_csv(path, nrows=5)
    print(df.head())
    print(df.dtypes)
    print(f"columns: {len(df.columns)}")


def inspect_xlsx(path: Path) -> None:
    print(f"\n{rel(path)}")
    df = pd.read_excel(path, nrows=5)
    print(df.head())
    print(df.dtypes)
    print(f"columns: {len(df.columns)}")


def inspect_json(path: Path) -> None:
    print(f"\n{rel(path)}")
    obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    print(f"type: {type(obj).__name__}")
    if isinstance(obj, dict):
        print("top keys:", list(obj.keys())[:20])
        if isinstance(obj.get("results"), list):
            print("results rows:", len(obj["results"]))
            if obj["results"]:
                print("first result keys:", list(obj["results"][0].keys())[:20])
                print("nested keys:", flatten_keys(obj["results"][0])[:30])
        if isinstance(obj.get("elements"), list):
            print("elements rows:", len(obj["elements"]))
            if obj["elements"]:
                print("first element keys:", list(obj["elements"][0].keys())[:20])
                print("nested keys:", flatten_keys(obj["elements"][0])[:30])
        if isinstance(obj.get("filings"), dict):
            recent = obj["filings"].get("recent", {})
            print("recent filing keys:", list(recent.keys())[:20])
            first_forms = recent.get("form", [])[:10]
            print("recent forms sample:", first_forms)
    elif isinstance(obj, list):
        print("list rows:", len(obj))
        if obj:
            print("first item keys:", list(obj[0].keys())[:20] if isinstance(obj[0], dict) else type(obj[0]).__name__)


def inspect_jsonl(path: Path) -> None:
    print(f"\n{rel(path)}")
    type_counts: Counter[str] = Counter()
    first_obj: Dict[str, Any] = {}
    line_count = 0
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            obj = json.loads(line)
            if not first_obj:
                first_obj = obj
            type_counts[str(obj.get("type", "<missing>"))] += 1
            line_count += 1
    print(f"rows: {line_count}")
    print("event types:", dict(type_counts.most_common(10)))
    print("first keys:", list(first_obj.keys())[:20])
    print("nested keys:", flatten_keys(first_obj)[:30])


def tokenize(line: str) -> List[str]:
    return re.split(r"\s+", line.strip()) if line.strip() else []


def inspect_text_like(path: Path) -> None:
    print(f"\n{rel(path)}")
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    print(f"rows: {len(lines)}")
    print("first lines:")
    for line in lines[:5]:
        print(line[:240])
    field_counts = Counter(len(tokenize(line)) for line in lines[:1000] if line.strip())
    print("field-count distribution:", dict(field_counts.most_common(10)))


def inspect_xml(path: Path) -> None:
    print(f"\n{rel(path)}")
    rows = []
    for _, elem in ET.iterparse(path, events=("end",)):
        if elem.tag == "row":
            rows.append(dict(list(elem.attrib.items())[:12]))
            elem.clear()
        if len(rows) >= 5:
            break
    print(f"sample row attrs: {rows}")


def main() -> None:
    files = sorted(path for path in DATA_DIR.rglob("*") if path.is_file())
    inspect_inventory(files)

    print_section("TABULAR QUICK CHECK")
    for path in files:
        suffix = path.suffix.lower()
        try:
            if suffix == ".parquet":
                inspect_parquet(path)
            elif suffix in {".csv", ".tsv", ".idx"}:
                inspect_csv_like(path)
            elif suffix == ".xlsx":
                inspect_xlsx(path)
        except Exception as exc:
            print(f"[WARN] Could not inspect {rel(path)}: {exc}")

    print_section("JSON/JSONL QUICK CHECK")
    for path in files:
        suffix = path.suffix.lower()
        try:
            if suffix == ".json":
                inspect_json(path)
            elif suffix == ".jsonl":
                inspect_jsonl(path)
        except Exception as exc:
            print(f"[WARN] Could not inspect {rel(path)}: {exc}")

    print_section("TEXT/LOG/FIXED-WIDTH QUICK CHECK")
    for path in files:
        suffix = path.suffix.lower()
        if suffix in {".txt", ".log", ".dat", ".dly"}:
            try:
                inspect_text_like(path)
            except Exception as exc:
                print(f"[WARN] Could not inspect {rel(path)}: {exc}")

    print_section("XML QUICK CHECK")
    for path in files:
        if path.suffix.lower() == ".xml":
            try:
                inspect_xml(path)
            except Exception as exc:
                print(f"[WARN] Could not inspect {rel(path)}: {exc}")

    print_section("MANIFEST SUMMARY")
    manifest = PROBE_ROOT / "reports" / "source_manifest.csv"
    if manifest.exists():
        with manifest.open("r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        print(f"sources: {len(rows)}")
        for row in rows:
            print(
                f"{row['source']} | rows={row['row_count']} | size={row['size_bytes']} | {row['local_sample']}"
            )
    else:
        print("source manifest not found")


if __name__ == "__main__":
    main()
