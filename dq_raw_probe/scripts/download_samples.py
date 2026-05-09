#!/usr/bin/env python3
import csv
import gzip
import io
import json
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import duckdb
import pandas as pd
import py7zr
import requests
from tqdm import tqdm


PROBE_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PROBE_ROOT.parent
DATA_DIR = PROBE_ROOT / "data"
REPORTS_DIR = PROBE_ROOT / "reports"
SEC_USER_AGENT = "dq-raw-probe ssseul@example.com"
DEFAULT_HEADERS = {"User-Agent": "dq-raw-probe/1.0"}


def log(message: str) -> None:
    print(f"[dq-probe] {message}", flush=True)


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def sql_quote(path: Path) -> str:
    return str(path).replace("'", "''")


def size_bytes(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def count_lines(path: Path) -> int:
    with path.open("rb") as f:
        return sum(1 for _ in f)


def request_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    return session


def download_file(
    session: requests.Session,
    url: str,
    dest: Path,
    headers: Optional[Dict[str, str]] = None,
    chunk_size: int = 1024 * 1024,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        log(f"skip existing {dest.relative_to(PROBE_ROOT)}")
        return dest

    log(f"download {url}")
    with session.get(url, headers=headers, stream=True, timeout=120) as response:
        response.raise_for_status()
        total = int(response.headers.get("content-length") or 0)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with tmp.open("wb") as f, tqdm(
            total=total,
            unit="B",
            unit_scale=True,
            desc=dest.name,
            leave=False,
        ) as bar:
            for chunk in response.iter_content(chunk_size=chunk_size):
                if chunk:
                    f.write(chunk)
                    bar.update(len(chunk))
        tmp.replace(dest)
    return dest


def write_text_lines(path: Path, lines: Iterable[str]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    row_count = 0
    with path.open("w", encoding="utf-8", newline="") as f:
        for row_count, line in enumerate(lines, start=1):
            f.write(line)
            if not line.endswith("\n"):
                f.write("\n")
    return row_count


def stream_gzip_lines(
    session: requests.Session,
    url: str,
    dest: Path,
    limit: int,
    headers: Optional[Dict[str, str]] = None,
) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"stream gzip sample {url}")
    with session.get(url, headers=headers, stream=True, timeout=180) as response:
        response.raise_for_status()
        response.raw.decode_content = False
        with gzip.GzipFile(fileobj=response.raw) as gz, dest.open(
            "w", encoding="utf-8", errors="replace", newline=""
        ) as out:
            row_count = 0
            for raw_line in gz:
                out.write(raw_line.decode("utf-8", errors="replace"))
                row_count += 1
                if row_count >= limit:
                    break
    return row_count


def sample_nyc_tlc() -> Dict[str, object]:
    source = "nyc_tlc_yellow_tripdata"
    source_dir = DATA_DIR / "nyc_tlc"
    source_dir.mkdir(parents=True, exist_ok=True)
    local_parquet = PROJECT_ROOT / "yellow_tripdata_2026-01.parquet"
    if not local_parquet.exists():
        raise FileNotFoundError(f"Missing local NYC TLC parquet: {local_parquet}")

    out_parquet = source_dir / "yellow_tripdata_2026_01_sample_1000.parquet"
    out_csv = source_dir / "yellow_tripdata_2026_01_sample_1000.csv"
    con = duckdb.connect()
    con.execute(
        f"""
        COPY (
          SELECT *
          FROM read_parquet('{sql_quote(local_parquet)}')
          LIMIT 1000
        )
        TO '{sql_quote(out_parquet)}' (FORMAT PARQUET)
        """
    )
    con.execute(
        f"""
        COPY (
          SELECT *
          FROM read_parquet('{sql_quote(local_parquet)}')
          LIMIT 1000
        )
        TO '{sql_quote(out_csv)}' (HEADER, DELIMITER ',')
        """
    )
    con.close()
    return {
        "source": source,
        "url": "local yellow_tripdata_2026-01.parquet",
        "format": "parquet,csv",
        "local_sample": str(out_parquet.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(out_parquet),
        "row_count": 1000,
        "notes": f"Also wrote {out_csv.relative_to(PROBE_ROOT)}; local full file not redownloaded.",
    }


def sample_gdelt(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "gdelt"
    source_dir.mkdir(parents=True, exist_ok=True)
    url = "http://data.gdeltproject.org/gkg/20260506.gkgcounts.csv.zip"
    archive = download_file(session, url, source_dir / "20260506.gkgcounts.csv.zip")
    sample_path = source_dir / "gdelt_gkgcounts_20260506_sample_1000.tsv"

    with zipfile.ZipFile(archive) as zf:
        member = zf.namelist()[0]
        with zf.open(member) as raw:
            reader = io.TextIOWrapper(raw, encoding="utf-8", errors="replace")
            rows = []
            for idx, line in enumerate(reader, start=1):
                rows.append(line)
                if idx >= 1000:
                    break
    row_count = write_text_lines(sample_path, rows)
    return {
        "source": "gdelt_gkgcounts",
        "url": url,
        "format": "zip,tsv",
        "local_sample": str(sample_path.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(sample_path),
        "row_count": row_count,
        "notes": "Kept compressed ZIP to test compressed structured ingestion.",
    }


def sample_uci_online_retail(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "uci_online_retail"
    source_dir.mkdir(parents=True, exist_ok=True)
    url = "https://archive.ics.uci.edu/static/public/352/online+retail.zip"
    archive = download_file(session, url, source_dir / "online_retail.zip")

    with zipfile.ZipFile(archive) as zf:
        xlsx_name = next(name for name in zf.namelist() if name.lower().endswith(".xlsx"))
        extracted = source_dir / Path(xlsx_name).name
        with zf.open(xlsx_name) as src, extracted.open("wb") as dst:
            shutil.copyfileobj(src, dst)

    df = pd.read_excel(extracted, nrows=1000)
    out_csv = source_dir / "online_retail_sample_1000.csv"
    out_xlsx = source_dir / "online_retail_sample_1000.xlsx"
    df.to_csv(out_csv, index=False)
    df.to_excel(out_xlsx, index=False)

    archive.unlink(missing_ok=True)
    extracted.unlink(missing_ok=True)
    return {
        "source": "uci_online_retail",
        "url": url,
        "format": "xlsx,csv",
        "local_sample": str(out_xlsx.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(out_xlsx),
        "row_count": len(df),
        "notes": f"Also wrote {out_csv.relative_to(PROBE_ROOT)}; removed full ZIP/XLSX after sampling.",
    }


def sample_uci_gas_sensor(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "uci_gas_sensor"
    source_dir.mkdir(parents=True, exist_ok=True)
    url = "https://archive.ics.uci.edu/static/public/224/gas+sensor+array+drift+dataset.zip"
    archive = download_file(session, url, source_dir / "gas_sensor_array_drift_dataset.zip")
    sample_path = source_dir / "gas_sensor_first_dat_sample_1000.txt"

    with zipfile.ZipFile(archive) as zf:
        dat_names = sorted(name for name in zf.namelist() if name.lower().endswith(".dat"))
        if not dat_names:
            raise RuntimeError("No .dat files found in UCI gas sensor archive")
        first_dat = dat_names[0]
        with zf.open(first_dat) as raw:
            reader = io.TextIOWrapper(raw, encoding="utf-8", errors="replace")
            rows = []
            for idx, line in enumerate(reader, start=1):
                rows.append(line)
                if idx >= 1000:
                    break

    row_count = write_text_lines(sample_path, rows)
    archive.unlink(missing_ok=True)
    return {
        "source": "uci_gas_sensor_drift",
        "url": url,
        "format": "zip,dat,text",
        "local_sample": str(sample_path.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(sample_path),
        "row_count": row_count,
        "notes": f"Sampled first DAT member: {first_dat}; removed full ZIP after sampling.",
    }


def sample_intel_lab(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "intel_lab"
    source_dir.mkdir(parents=True, exist_ok=True)
    data_url = "https://db.csail.mit.edu/labdata/data.txt.gz"
    loc_url = "https://db.csail.mit.edu/labdata/mote_locs.txt"
    sample_path = source_dir / "intel_lab_sample_1000.txt"
    row_count = stream_gzip_lines(session, data_url, sample_path, limit=1000)
    loc_path = download_file(session, loc_url, source_dir / "mote_locs.txt")
    return {
        "source": "intel_lab_sensor",
        "url": data_url,
        "format": "txt.gz,txt",
        "local_sample": str(sample_path.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(sample_path),
        "row_count": row_count,
        "notes": f"Also downloaded lookup {loc_path.relative_to(PROBE_ROOT)}.",
    }


def sample_noaa_ghcn(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "noaa_ghcn"
    source_dir.mkdir(parents=True, exist_ok=True)
    base_url = "https://www.ncei.noaa.gov/pub/data/ghcn/daily"
    for name in ["readme.txt", "ghcnd-stations.txt", "ghcnd-countries.txt"]:
        download_file(session, f"{base_url}/{name}", source_dir / name)

    stations_path = source_dir / "ghcnd-stations.txt"
    station_lines = stations_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    candidates = [line[:11] for line in station_lines if line.startswith("VM")]
    if not candidates:
        candidates = [line[:11] for line in station_lines if line[:11].strip()]

    selected_id = None
    full_path = None
    for station_id in candidates[:50]:
        url = f"{base_url}/all/{station_id}.dly"
        response = session.get(url, timeout=60)
        if response.status_code == 200 and response.content.strip():
            selected_id = station_id
            full_path = source_dir / f"{station_id}.dly"
            full_path.write_bytes(response.content)
            break

    if not selected_id or not full_path:
        raise RuntimeError("Could not find a downloadable NOAA GHCN station file")

    sample_path = source_dir / f"{selected_id}_sample_200_lines.dly"
    rows = full_path.read_text(encoding="utf-8", errors="ignore").splitlines()[:200]
    row_count = write_text_lines(sample_path, rows)
    return {
        "source": "noaa_ghcn_daily",
        "url": f"{base_url}/all/{selected_id}.dly",
        "format": "fixed-width,dly,txt",
        "local_sample": str(sample_path.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(sample_path),
        "row_count": row_count,
        "notes": f"Selected station {selected_id}; metadata files retained.",
    }


def sample_sec_edgar(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "sec_edgar"
    source_dir.mkdir(parents=True, exist_ok=True)
    sec_headers = {"User-Agent": SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"}
    submissions_url = "https://data.sec.gov/submissions/CIK0000320193.json"
    idx_url = "https://www.sec.gov/Archives/edgar/daily-index/2026/QTR2/master.20260508.idx"
    submissions_path = download_file(
        session, submissions_url, source_dir / "CIK0000320193_submissions.json", headers=sec_headers
    )
    idx_path = download_file(session, idx_url, source_dir / "master_20260508.idx", headers=sec_headers)
    data = json.loads(submissions_path.read_text(encoding="utf-8"))
    recent_count = len(data.get("filings", {}).get("recent", {}).get("form", []))
    return {
        "source": "sec_edgar",
        "url": submissions_url,
        "format": "api-json,idx",
        "local_sample": str(submissions_path.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(submissions_path),
        "row_count": recent_count,
        "notes": f"Also wrote {idx_path.relative_to(PROBE_ROOT)}; SEC UA is placeholder.",
    }


def sample_openfda(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "openfda_drug_event"
    source_dir.mkdir(parents=True, exist_ok=True)
    url = "https://api.fda.gov/drug/event.json"
    response = session.get(url, params={"limit": 10}, timeout=120)
    response.raise_for_status()
    payload = response.json()
    out = source_dir / "drug_event_limit_10.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "source": "openfda_drug_event",
        "url": f"{url}?limit=10",
        "format": "api-json",
        "local_sample": str(out.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(out),
        "row_count": len(payload.get("results", [])),
        "notes": "Nested JSON with patient, drug, reaction and optional fields.",
    }


def sample_gharchive(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "gharchive"
    source_dir.mkdir(parents=True, exist_ok=True)
    url = "https://data.gharchive.org/2026-05-01-0.json.gz"
    out = source_dir / "gharchive_2026_05_01_00_sample_1000.jsonl"
    row_count = stream_gzip_lines(session, url, out, limit=1000)
    return {
        "source": "gharchive",
        "url": url,
        "format": "jsonl.gz,jsonl",
        "local_sample": str(out.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(out),
        "row_count": row_count,
        "notes": "Streamed first 1000 GitHub event JSON lines; no full GZ retained.",
    }


def sample_wikimedia_pageviews(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "wikimedia_pageviews"
    source_dir.mkdir(parents=True, exist_ok=True)
    url = "https://dumps.wikimedia.org/other/pageviews/2026/2026-05/pageviews-20260501-000000.gz"
    out = source_dir / "pageviews_20260501_00_sample_1000.txt"
    row_count = stream_gzip_lines(session, url, out, limit=1000)
    return {
        "source": "wikimedia_pageviews",
        "url": url,
        "format": "txt.gz,txt",
        "local_sample": str(out.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(out),
        "row_count": row_count,
        "notes": "Streamed first 1000 pageview rows; no full GZ retained.",
    }


def sample_loghub_apache(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "loghub_apache"
    source_dir.mkdir(parents=True, exist_ok=True)
    url = "https://zenodo.org/records/1147681/files/Apache.tar.gz?download=1"
    archive = download_file(session, url, source_dir / "Apache.tar.gz")
    sample_path = source_dir / "apache_sample_100.log"

    with tarfile.open(archive, "r:gz") as tf:
        members = [m for m in tf.getmembers() if m.isfile()]
        preferred = [m for m in members if m.name.lower().endswith((".log", ".txt"))]
        member = (preferred or members)[0]
        extracted = tf.extractfile(member)
        if extracted is None:
            raise RuntimeError("Could not read selected LogHub member")
        rows = []
        for idx, raw_line in enumerate(extracted, start=1):
            rows.append(raw_line.decode("utf-8", errors="replace"))
            if idx >= 100:
                break

    row_count = write_text_lines(sample_path, rows)
    return {
        "source": "loghub_apache",
        "url": url,
        "format": "tar.gz,log",
        "local_sample": str(sample_path.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(sample_path),
        "row_count": row_count,
        "notes": f"Kept small tar.gz; sampled member {member.name}.",
    }


def sample_stackexchange_xml(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "stackexchange_xml"
    source_dir.mkdir(parents=True, exist_ok=True)
    url = "https://archive.org/download/stackexchange/webmasters.meta.stackexchange.com.7z"
    archive = download_file(session, url, source_dir / "webmasters.meta.stackexchange.com.7z")
    sample_path = source_dir / "posts_sample.xml"

    with tempfile.TemporaryDirectory() as tmp_name:
        tmp_dir = Path(tmp_name)
        with py7zr.SevenZipFile(archive, mode="r") as zf:
            names = zf.getnames()
            posts_member = next(name for name in names if name.endswith("Posts.xml"))
            zf.extract(path=tmp_dir, targets=[posts_member])
        posts_path = tmp_dir / posts_member
        row_lines: List[str] = []
        with posts_path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.lstrip().startswith("<row "):
                    row_lines.append(line.rstrip("\n"))
                if len(row_lines) >= 80:
                    break

    with sample_path.open("w", encoding="utf-8", newline="") as out:
        out.write('<?xml version="1.0" encoding="utf-8"?>\n')
        out.write("<posts>\n")
        for line in row_lines:
            out.write(f"  {line.strip()}\n")
        out.write("</posts>\n")

    return {
        "source": "stackexchange_xml",
        "url": url,
        "format": "7z,xml",
        "local_sample": str(sample_path.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(sample_path),
        "row_count": len(row_lines),
        "notes": "Kept small 7z; sample XML wrapped with root element for parsing.",
    }


def sample_osm_overpass(session: requests.Session) -> Dict[str, object]:
    source_dir = DATA_DIR / "osm_overpass"
    source_dir.mkdir(parents=True, exist_ok=True)
    query_path = source_dir / "hoankiem_query.overpassql"
    query = """[out:json][timeout:25];
(
  node["amenity"](21.025,105.845,21.035,105.860);
  way["highway"](21.025,105.845,21.035,105.860);
  relation["type"="route"](21.025,105.845,21.035,105.860);
);
out body;
>;
out skel qt;
"""
    query_path.write_text(query, encoding="utf-8")
    url = "https://overpass-api.de/api/interpreter"
    response = session.post(url, data={"data": query}, timeout=120)
    response.raise_for_status()
    payload = response.json()
    out = source_dir / "hoankiem_osm_sample.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "source": "osm_overpass_hoankiem",
        "url": url,
        "format": "api-json,geospatial",
        "local_sample": str(out.relative_to(PROBE_ROOT)),
        "size_bytes": size_bytes(out),
        "row_count": len(payload.get("elements", [])),
        "notes": f"Query saved at {query_path.relative_to(PROBE_ROOT)}; no Geofabrik full download.",
    }


def write_manifest(rows: List[Dict[str, object]]) -> None:
    out = REPORTS_DIR / "source_manifest.csv"
    fieldnames = ["source", "url", "format", "local_sample", "size_bytes", "row_count", "notes"]
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    log(f"wrote {out.relative_to(PROBE_ROOT)}")


def write_candidate_matrix(rows: List[Dict[str, object]]) -> None:
    recommendations = {
        "nyc_tlc_yellow_tripdata": ("Yes", "Primary structured Parquet/lakehouse demo; strong for schema, null, outlier, date/time validation."),
        "gdelt_gkgcounts": ("Maybe", "Good compressed TSV/encoding probe; use if multilingual delimiter/encoding cases are needed."),
        "uci_online_retail": ("Yes", "Best XLSX transactional demo; duplicates, cancellations, missing customers, negative quantities."),
        "uci_gas_sensor_drift": ("Yes", "Best concept/data drift dataset; DAT text is also useful for parser robustness."),
        "intel_lab_sensor": ("Yes", "Good IoT time-series text sample with sensor metadata lookup."),
        "noaa_ghcn_daily": ("Maybe", "Good fixed-width climate format; use if fixed-width parser is part of demo."),
        "sec_edgar": ("Maybe", "Good JSON + IDX financial source; keep if API/index parsing is required."),
        "openfda_drug_event": ("Yes", "Best nested API JSON source for semi-structured inference."),
        "gharchive": ("Yes", "Best JSONL event stream; payload shape changes by event type."),
        "wikimedia_pageviews": ("Maybe", "Useful text log aggregate; large full files but tiny streamed samples work well."),
        "loghub_apache": ("Yes", "Direct log-file use case for timestamp/template parsing."),
        "stackexchange_xml": ("Maybe", "Good XML sample; keep if XML support is needed in FR-01 demo."),
        "osm_overpass_hoankiem": ("Optional", "Good geospatial nested JSON; keep optional unless dashboard/map use case appears."),
    }
    out = REPORTS_DIR / "minio_candidate_matrix.md"
    lines = [
        "# MinIO Candidate Matrix",
        "",
        "| Source | Format | Push to MinIO? | Reason | Local sample |",
        "|---|---|---:|---|---|",
    ]
    for row in rows:
        decision, reason = recommendations.get(str(row["source"]), ("Maybe", "Needs manual review."))
        lines.append(
            f"| {row['source']} | {row['format']} | {decision} | {reason} | `{row['local_sample']}` |"
        )
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"wrote {out.relative_to(PROBE_ROOT)}")


def main() -> None:
    ensure_dirs()
    session = request_session()
    tasks = [
        sample_nyc_tlc,
        lambda: sample_gdelt(session),
        lambda: sample_uci_online_retail(session),
        lambda: sample_uci_gas_sensor(session),
        lambda: sample_intel_lab(session),
        lambda: sample_noaa_ghcn(session),
        lambda: sample_sec_edgar(session),
        lambda: sample_openfda(session),
        lambda: sample_gharchive(session),
        lambda: sample_wikimedia_pageviews(session),
        lambda: sample_loghub_apache(session),
        lambda: sample_stackexchange_xml(session),
        lambda: sample_osm_overpass(session),
    ]

    manifest_rows: List[Dict[str, object]] = []
    failures: List[str] = []
    for task in tasks:
        try:
            row = task()
            manifest_rows.append(row)
            log(f"ok {row['source']} -> {row['local_sample']}")
        except Exception as exc:
            name = getattr(task, "__name__", "task")
            message = f"{name}: {exc}"
            failures.append(message)
            log(f"FAIL {message}")

    write_manifest(manifest_rows)
    write_candidate_matrix(manifest_rows)

    if failures:
        failure_report = REPORTS_DIR / "download_failures.txt"
        failure_report.write_text("\n".join(failures) + "\n", encoding="utf-8")
        log(f"wrote {failure_report.relative_to(PROBE_ROOT)}")
        raise SystemExit(1)

    log("all dataset samples downloaded")


if __name__ == "__main__":
    main()
