# Data Quality Scenario Coverage

Generated from the local samples under `dq_raw_probe/data`.

## Executive Summary

The current local probe set covers most project scenarios for structured and semi-structured data quality:

- Structured tabular validation: NYC TLC, UCI Online Retail, GDELT, SEC IDX.
- Semi-structured/nested validation: openFDA, GH Archive, SEC submissions, OSM Overpass.
- Log/text/fixed-width parsing: LogHub Apache, Wikimedia Pageviews, NOAA GHCN, Intel Lab, UCI Gas Sensor.
- Quality dimensions: completeness, validity, uniqueness, timeliness, schema variability, anomaly/outlier detection, and parsing reliability.
- Drift/anomaly monitoring: GH Archive payload variation, openFDA optional nested fields, NYC distribution/outlier checks, and UCI Gas Sensor concept-drift source.

Important gaps:

- Accuracy against an external ground truth is not fully covered yet. It needs a reference table or contract, for example expected fare rules, product catalog, or station metadata constraints.
- Cross-system consistency is only partially covered. UCI Online Retail and Intel mote locations can support joins, but true CRM-vs-accounting style consistency requires paired datasets.
- UCI Gas Sensor currently samples only `Dataset/batch1.dat`, so it is good for sparse/DAT parsing and class distribution, but not yet enough to demonstrate drift across batches.
- Intel Lab first 1,000 rows cover numeric anomalies, but only `moteid=1`; it is not yet ideal for sensor/location join or multi-sensor distribution checks.
- NYC TLC sample has range anomalies, but no nulls in the 1,000-row local sample. The full local Parquet does contain nulls.

## Coverage Matrix

| DQ scenario | Covered by | Verified evidence |
|---|---|---|
| Schema/type validation for Parquet | NYC TLC | 1,000 rows, 20 columns, Parquet schema parses with timestamp/numeric/string fields. |
| Range and outlier validation | NYC TLC | Sample has `7` zero-distance trips, `7` negative fares, `12` zero-passenger trips. Full file has `125,738` nonpositive distances, `39,463` negative fares, max distance `269,097.48`. |
| Completeness/null checks | UCI Online Retail, NOAA, OSM, openFDA, full NYC | UCI sample has `1` null `CustomerID`; NOAA has `197/200` lines with `-9999`; OSM has `38,238` elements without tags; openFDA has `4` patient keysets; full NYC has `1,088,058` null `passenger_count`. |
| Duplicate/uniqueness checks | UCI Online Retail, GH Archive, SEC, GDELT | UCI sample has `55` duplicate `InvoiceNo + StockCode` and `23` full duplicate rows; GH Archive has `0` duplicate event ids; SEC has `0` duplicate accession numbers; GDELT has `0` duplicate full lines. |
| Date/time validity and order | NYC TLC, UCI Online Retail, Intel Lab, GH Archive, SEC | NYC pickup range `2025-12-31 23:57:29` to `2026-01-01 01:00:59`, no dropoff-before-pickup rows; Intel has `1` out-of-order timestamp pair; GH Archive has `2` out-of-order event pairs; SEC dates span `2015-05-05` to `2026-05-08`. |
| Delimiter and compressed structured parsing | GDELT | ZIP retained; TSV sample has `1,000` rows, all with `15` fields, `8` lines contain non-ASCII characters. |
| XLSX transactional data quality | UCI Online Retail | 1,000 rows, 8 columns; contains missing customer, negative quantity, nonpositive price, duplicate invoice-stock pairs. |
| Sparse/DAT text parsing | UCI Gas Sensor | `445` rows from `batch1.dat`; all rows have `128` features; labels cover gas classes `1` through `6`. |
| IoT time-series numeric anomaly checks | Intel Lab | 1,000 rows, all 8 fields; no numeric parse failures; temperature range `17.509` to `122.153`, humidity range `-3.91901` to `39.4502`. |
| Fixed-width climate parsing | NOAA GHCN | 200 `.dly` lines, all length `269`; elements include `TMAX`, `TMIN`, `TAVG`, `PRCP`; missing marker appears in `197` lines. |
| API JSON and aligned array validation | SEC EDGAR | Submissions JSON recent arrays all length `1,000`; daily IDX has `6,441` rows with `0` bad pipe-delimited rows. |
| Deep nested JSON and optional fields | openFDA | 10 records; patient schema appears in `4` keysets; drug array counts vary from `1` to `9`; reaction array counts vary from `1` to `4`. |
| JSONL event stream and schema drift | GH Archive | 1,000 events; top types include PushEvent, CreateEvent, PullRequestEvent, IssuesEvent; `13` payload keysets. |
| Structured log parsing | LogHub Apache | 100 rows; regex parse failures `0`; levels include `notice=30`, `error=70`. |
| XML attributes and embedded HTML | Stack Exchange XML | 80 XML rows; post types `1` and `2`; `7` rows missing `OwnerUserId`; all 80 rows contain embedded HTML in `Body`. |
| Geospatial semi-structured JSON | OSM Overpass | `40,161` elements; node/way/relation types; `1,923` tagged elements and `38,238` skeleton elements without tags; no node missing lat/lon. |

## Dataset-by-Dataset Verdict

| Dataset | Best use in demo | Verdict |
|---|---|---|
| NYC TLC | Parquet schema, numeric ranges, fare/distance outliers, date/time checks | Strong. Add a null-focused sample from full file if the demo needs completeness on taxi fields. |
| GDELT GKG Counts | Compressed TSV, delimiter consistency, encoding/non-ASCII handling | Good. Good parser/ingestion test, less useful for semantic DQ unless rules are defined. |
| UCI Online Retail | XLSX ingestion, missing customer, negative quantity, duplicate invoice lines | Strong. Current sample already contains useful DQ failures. |
| UCI Gas Sensor Drift | Sparse text parsing, labels, drift source | Partial. Current sample does not prove cross-batch drift; take rows from multiple `batch*.dat` files for drift demo. |
| Intel Lab Sensor | Time-series numeric anomaly, timestamp order, sensor readings | Partial. Good anomaly sample, but first 1,000 rows only cover `moteid=1`; sample more motes for location/join checks. |
| NOAA GHCN Daily | Fixed-width ASCII, missing markers, element-code validation | Good. Strong for parser and missing-value handling. |
| SEC EDGAR | API JSON arrays, pipe-delimited index, financial filing dates | Good. Good semi-structured + index parsing source. |
| openFDA Drug Event | Nested JSON, optional fields, arrays of drug/reaction | Strong. Very good for schema inference and nested validation. |
| GH Archive | JSONL event stream, payload schema variation, event id idempotency | Strong. Very good for schema drift and streaming-style validation. |
| Wikimedia Pageviews | Gzipped log-like text, Unicode titles, count validation | Good. Simple but useful for text parsing. |
| LogHub Apache | Raw logs, timestamp/level/message parsing | Strong. Directly matches log-file scope. |
| Stack Exchange XML | XML row attributes, nullable attrs, embedded HTML text | Good. Keep if XML support is in demo scope. |
| OSM Overpass | Geospatial JSON, node/way/relation variation, missing tags | Optional/Good. Useful if geospatial semi-structured support matters. |

## Recommended Improvements Before MinIO

1. Add `nyc_tlc_quality_cases.parquet` from the full local Parquet with targeted rows for null `passenger_count`, nonpositive distance, negative fare, and high-distance outliers.
2. Replace or supplement UCI Gas Sensor sample with a multi-batch sample, for example 100 rows from each `Dataset/batch*.dat`, so Drift Detection Agent can compare distributions across batches.
3. Replace or supplement Intel Lab sample with a stratified sample across multiple `moteid` values to test metadata joins with `mote_locs.txt`.
4. Add a small reference/contract table for accuracy and consistency scenarios, because raw public datasets alone do not prove correctness against ground truth.
