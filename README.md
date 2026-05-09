# Prep Data

Local dataset probe workspace for the Multi-Agent Data Quality project.

## Contents

- `dq_raw_probe/scripts/download_samples.py`: download and generate small local samples from public structured/semi-structured datasets.
- `dq_raw_probe/scripts/inspect_samples.py`: inspect schemas, JSON keys, XML attrs, field counts, and basic parseability.
- `dq_raw_probe/reports/source_manifest.csv`: dataset source manifest.
- `dq_raw_probe/reports/sample_inspection.txt`: inspection output.
- `dq_raw_probe/reports/minio_candidate_matrix.md`: MinIO candidate recommendations.
- `dq_raw_probe/reports/dq_scenario_coverage.md`: data quality scenario coverage and verified evidence.

## Run

```bash
cd dq_raw_probe
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/download_samples.py
.venv/bin/python scripts/inspect_samples.py | tee reports/sample_inspection.txt
```

The repository intentionally excludes local virtual environments and large root-level raw/exported files. The small samples under `dq_raw_probe/data` are kept for reproducible inspection.
