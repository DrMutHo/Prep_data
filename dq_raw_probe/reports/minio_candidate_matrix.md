# MinIO Candidate Matrix

| Source | Format | Push to MinIO? | Reason | Local sample |
|---|---|---:|---|---|
| nyc_tlc_yellow_tripdata | parquet,csv | Yes | Primary structured Parquet/lakehouse demo; strong for schema, null, outlier, date/time validation. | `data/nyc_tlc/yellow_tripdata_2026_01_sample_1000.parquet` |
| gdelt_gkgcounts | zip,tsv | Maybe | Good compressed TSV/encoding probe; use if multilingual delimiter/encoding cases are needed. | `data/gdelt/gdelt_gkgcounts_20260506_sample_1000.tsv` |
| uci_online_retail | xlsx,csv | Yes | Best XLSX transactional demo; duplicates, cancellations, missing customers, negative quantities. | `data/uci_online_retail/online_retail_sample_1000.xlsx` |
| uci_gas_sensor_drift | zip,dat,text | Yes | Best concept/data drift dataset; DAT text is also useful for parser robustness. | `data/uci_gas_sensor/gas_sensor_first_dat_sample_1000.txt` |
| intel_lab_sensor | txt.gz,txt | Yes | Good IoT time-series text sample with sensor metadata lookup. | `data/intel_lab/intel_lab_sample_1000.txt` |
| noaa_ghcn_daily | fixed-width,dly,txt | Maybe | Good fixed-width climate format; use if fixed-width parser is part of demo. | `data/noaa_ghcn/VM000048900_sample_200_lines.dly` |
| sec_edgar | api-json,idx | Maybe | Good JSON + IDX financial source; keep if API/index parsing is required. | `data/sec_edgar/CIK0000320193_submissions.json` |
| openfda_drug_event | api-json | Yes | Best nested API JSON source for semi-structured inference. | `data/openfda_drug_event/drug_event_limit_10.json` |
| gharchive | jsonl.gz,jsonl | Yes | Best JSONL event stream; payload shape changes by event type. | `data/gharchive/gharchive_2026_05_01_00_sample_1000.jsonl` |
| wikimedia_pageviews | txt.gz,txt | Maybe | Useful text log aggregate; large full files but tiny streamed samples work well. | `data/wikimedia_pageviews/pageviews_20260501_00_sample_1000.txt` |
| loghub_apache | tar.gz,log | Yes | Direct log-file use case for timestamp/template parsing. | `data/loghub_apache/apache_sample_100.log` |
| stackexchange_xml | 7z,xml | Maybe | Good XML sample; keep if XML support is needed in FR-01 demo. | `data/stackexchange_xml/posts_sample.xml` |
| osm_overpass_hoankiem | api-json,geospatial | Optional | Good geospatial nested JSON; keep optional unless dashboard/map use case appears. | `data/osm_overpass/hoankiem_osm_sample.json` |
