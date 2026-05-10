# Prep Data

Local dataset probe workspace for the Multi-Agent Data Quality project.

## Contents

- `dq_raw_probe/scripts/download_samples.py`: download and generate small local samples from public structured/semi-structured datasets.
- `dq_raw_probe/scripts/inspect_samples.py`: inspect schemas, JSON keys, XML attrs, field counts, and basic parseability.
- `dq_raw_probe/scripts/taxonomy_probe.py`: taxonomy-driven probe from `prep_data.md`, with source trust checks, post-download safety scans, and scenario verification.
- `dq_raw_probe/reports/source_manifest.csv`: dataset source manifest.
- `dq_raw_probe/reports/sample_inspection.txt`: inspection output.
- `dq_raw_probe/reports/minio_candidate_matrix.md`: MinIO candidate recommendations.
- `dq_raw_probe/reports/dq_scenario_coverage.md`: data quality scenario coverage and verified evidence.
- `dq_raw_probe/reports/dataset_type_coverage.csv`: tabular summary of dataset formats, data categories, covered DQ scenarios, and responsible agents.
- `dq_raw_probe/reports/raw_data_taxonomy_tree.md`: data type -> DQ scenario -> dataset tree.
- `dq_raw_probe/reports/raw_data_taxonomy_tree.mmd`: Mermaid code only, ready to paste into Mermaid Live Editor.
- `dq_raw_probe/reports/taxonomy_dataset_matrix.csv`: taxonomy matrix with source/download status.
- `dq_raw_probe/reports/source_security_audit.csv`: allowlist, transport, SHA-256, and post-download safety scan results.
- `dq_raw_probe/reports/scenario_glossary.csv`: explanation of what each DQ scenario means.
- `dq_raw_probe/reports/scenario_explanation_detailed.md`: presentation-ready scenario explanations with pass and violation examples.
- `dq_raw_probe/reports/scenario_verification.csv`: measured evidence for each scenario claim.
- `dq_raw_probe/reports/taxonomy_probe_report.md`: final readable taxonomy report.

## Run

```bash
cd dq_raw_probe
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/download_samples.py
.venv/bin/python scripts/inspect_samples.py | tee reports/sample_inspection.txt
.venv/bin/python scripts/taxonomy_probe.py
```

The repository intentionally excludes local virtual environments and large root-level raw/exported files. The small samples under `dq_raw_probe/data` are kept for reproducible inspection.
