# Taxonomy dữ liệu raw và nguồn dataset public để cover kiểm thử data-quality cho structured và semi-structured data

## Executive summary

Nếu mục tiêu của bạn là dựng một “vườn test” dữ liệu raw đủ đa dạng để cover phần lớn kịch bản data-quality thực tế cho dữ liệu **có cấu trúc** và **bán cấu trúc**, thì bộ nguồn mạnh nhất hiện nay không nằm ở một nơi duy nhất mà phải ghép từ hai nhóm: **dữ liệu production-scale thật** như urlGDELTturn24view0, urlGH Archiveturn16search0, urlSEC data.sec.gov APIsturn21search5, urlopenFDA Drug Event APIturn1search2, urlWikimedia viwiki dump indexturn2search0, urlNYC TLC Trip Record Dataturn0search0, urlNOAA GHCN Dailyturn1search1, urlOpen Targets data downloadsturn26search4; và **corpus conformance / edge-case** như urlCSVW Test Casesturn6search0, urlJSONTestSuiteturn19search0, urlApache Avro docs and examplesturn27search9, urlApache ORC examplesturn15search2 và urlW3C XML Schema test suiteturn20search1. citeturn24view0turn24view3turn22view2turn17view2turn36view0turn24view2turn17view3turn29view0turn6search0turn19search0turn27search9turn15search2turn20search1

Khuyến nghị thực tế là chia seed datasets thành hai tầng. **Tầng một** là dữ liệu thật, đủ lớn, có version, có chunk theo giờ/tháng/ngày và có drift theo thời gian để test parser, ingestion, incremental load, partitioning và reconciliation. **Tầng hai** là bộ test suite nhỏ nhưng rất sắc để đập vào parser ở các cạnh khó như delimiter lạ, header absent, trailing comma JSON, union/logical type Avro hoặc khác biệt version/codec ORC. citeturn24view0turn24view3turn17view1turn22view0turn29view0turn6search0turn19search0turn15search10

Có một số kịch bản mà public data “đẹp” gần như không cung cấp sẵn theo cách chính thức: **archive bị corrupt có chủ đích**, **partial download**, **XML malformed kiểu cắt dở**, **workbook Excel có merged cells / hidden sheets / formulas rất xấu nhưng vẫn là nguồn chính thức đáng tin**, và **fixed-width có trailer/control total kiểu mainframe cổ điển**. Với các kịch bản này, cách đúng nhất là lấy một dataset thật làm base rồi **mutate cục bộ sau khi tải sample**; đó không phải là “sinh dữ liệu giả” cho business content, mà là tạo lỗi/cạnh parser cho test harness. citeturn17view1turn36view0turn25search1turn30search8

## Sơ đồ cây taxonomy kiểu dữ liệu và nhóm kịch bản

Sơ đồ dưới đây là taxonomy ở mức đủ dùng cho một test matrix ingestion/data-quality. Mỗi lá là một nhóm kịch bản cụ thể; bảng ngay sau đó ánh xạ từng lá sang 1–2 nguồn dataset public phù hợp nhất hiện có. Taxonomy này được tổng hợp từ tài liệu chính thức của các định dạng và nguồn dữ liệu thực tế: CSVW cho CSV, JSON/JSONL corpus và API thực, XML dump/harvesting, Parquet release docs, Avro/ORC examples, NOAA fixed-width, Wikimedia dumps, OSM/USGS geospatial feeds. citeturn6search0turn19search0turn22view0turn22view2turn23view2turn24view2turn29view0turn27search9turn15search2turn17view3turn36view0turn36view1turn22view4

```mermaid
mindmap
  root((Raw data phổ biến))
    CSV
      Dialect & layout
        delimiter / header / encoding / BOM
        quoted field / newline / embedded separator
      Semantics
        mixed types / null / timestamp / row-shape drift
    JSON và JSONL
      Syntax
        malformed JSON / trailing commas / BOM
      Structure
        missing keys / nested arrays / heterogeneous records
      Transport
        JSONL partial line / chunk streaming / pagination / rate-limit
    XML
      Validation
        namespaces / schema / prefix handling
      Content
        mixed content / escaped markup / CDATA-like blocks
      Bulk ingest
        large dump / compressed XML / truncation resilience
    TXT và log
      Layout
        heterogeneous templates / comments / free-text tails
      Time
        timestamp formats / timezone / sub-second precision
      Streaming
        gzip text batches / partial lines / rotation-like truncation
    Parquet
      Schema
        add-drop columns / type drift / month-to-month evolution
      Layout
        partitions / nested columns / remote selective read
    Avro
      Compatibility
        writer-reader schema evolution / defaults / aliases
      Types
        unions / logical types / nested arrays-maps
    ORC
      Compatibility
        decimals / timestamps / legacy timezone
      Physical layout
        stripes / null placement / compression-version differences
    XLSX
      Workbook structure
        multi-sheet / metadata tabs / header offset
      Cell semantics
        formulas / merged cells / hidden sheets / date serials / blanks
    Fixed-width
      Layout
        column offsets / short-overlong records / alignment
      Semantics
        sign-scale rules / sentinels / trailer-control totals
    Compressed archives
      Integrity
        checksums / nested zip-gz-tar.gz
      Failure modes
        corrupt compression / partial download / retry-resume
    Geospatial structured
      OSM family
        node-way-relation / sparse tags / relation depth
      GeoJSON family
        FeatureCollection / detail links / bbox / geometry variants
```

## Bảng tóm tắt ánh xạ kiểu dữ liệu → kịch bản → dataset

Ghi chú ngắn về cột kích thước: khi trang chính thức công bố size trực tiếp, tôi ghi gần đúng theo số đó; khi không có size cố định, tôi ghi theo **cỡ phát hành** như hourly/monthly/partitioned/API response.

| Kiểu dữ liệu | Kịch bản cụ thể | Dataset ví dụ | Kích thước ước tính | Lý do phù hợp |
|---|---|---|---|---|
| CSV | delimiter khác chuẩn, header có/không, whitespace, comment rows | urlCSVW Test Casesturn6search0; urlW3C CSVW repositoryturn6search5 | KB–MB | CSVW có test riêng cho `header=absent`, delimiter, trim, commentPrefix và nhiều biến thể dialect. citeturn7view0turn8view3 |
| CSV | quoted field chứa newline, embedded separator, edge escaping | urlcsv-spectrumturn6search1 | vài KB | `csv-spectrum` là acid-test corpus cho parser CSV, đặc biệt hữu ích cho quoted newline và escaping bất thường. citeturn6search1turn9search0 |
| CSV | mixed types, null-like values, timestamp fields, row-shape drift ở file lớn | urlGDELT Event Filesturn25search1; urlNOAA GHCN by-year CSV format docsturn18search5 | mỗi file từ MB đến GB | GDELT cho CSV/tabular quy mô lớn có cập nhật liên tục; GHCN by-year CSV cho date field, value/flag, và kiểu dữ liệu hỗn hợp theo cột. citeturn24view0turn25search1turn18search5 |
| JSON / JSONL | malformed JSON, trailing comma, unicode/BOM edge cases | urlJSONTestSuiteturn19search0; urlTC39 test262turn19search3 | KB–MB | Đây là corpus tốt nhất để thử parser JSON ở các ca invalid/implementation-defined mà dữ liệu production hiếm khi công bố có chủ đích. citeturn19search0turn19search3 |
| JSON / JSONL | missing keys, optional objects, nested arrays, record shape không đồng nhất | urlopenFDA Drug Event APIturn1search2; urlSEC data.sec.gov APIsturn21search5 | API response KB–MB; bulk snapshot lớn | openFDA có cấu trúc nested và mức độ đầy đủ khác nhau giữa report; SEC company facts/submissions có JSON nested, array theo kỳ filings và bulk nightly ZIP. citeturn17view2turn22view2 |
| JSONL | one-object-per-line, chunk theo giờ, event type drift theo thời gian | urlGH Archiveturn16search0 | không cố định; hourly `.json.gz` | GH Archive phát hành archive theo giờ dưới dạng `.json.gz`, rất phù hợp để test streaming JSONL và drift giữa event types. citeturn24view3 |
| JSON API | pagination, `limit/skip`, `search_after`, rate limit, bulk fallback | urlopenFDA paging docsturn21search0; urlSEC Developer Resourcesturn0search11 | API + nightly bulk | openFDA có `limit`, `skip`, `search_after`; SEC có guideline fair-access 10 req/s, daily/full index và nightly bulk ZIP nên rất tốt để test API error handling và fallback sang bulk. citeturn22view0turn22view1turn17view1turn22view2 |
| XML | namespaces, schema/XSD validation, prefix/default namespace handling | urlW3C XML Schema test suiteturn20search1; urlSEC XBRL taxonomy XML exampleturn10search1 | KB–MB | `w3c/xsdtests` là corpus chính thức cho XML Schema; SEC XBRL XML là ví dụ production-grade, namespace-heavy. citeturn20search1turn10search1 |
| XML | mixed content, escaped markup, text block dài trong node | urlWikimedia viwiki dump indexturn2search0 | từ chục MB tới nhiều GB | Wikimedia XML dump chứa text wiki rất dài trong các page revisions và là nguồn thực tế tốt hơn hầu hết XML demo nhỏ. citeturn36view0 |
| XML | dump XML rất lớn, file nén, multi-part, ingest chịu được file cắt dở | urlWikimedia viwiki dump indexturn2search0; urlarXiv OAI-PMH metadata accessturn10search2 | từ MB đến GB | viwiki có dump XML/bz2/gz nhiều biến thể và checksum; arXiv OAI-PMH cho bài toán harvest incremental, page-like retrieval và datestamp caveat. citeturn36view0turn23view2 |
| TXT / log | heterogeneous log templates, log levels, token count thay đổi, free-text tails | urlLogHub repositoryturn11search1; urlLogHub Zenodo recordturn11search0 | từ MB tới GB tùy bộ log | LogHub được xây riêng để benchmark log parsing trên nhiều hệ thống khác nhau, nên rất hợp cho parsing robustness hơn là business semantics. citeturn11search0turn11search1 |
| TXT / log | timestamp formats, timezone, millisecond precision, sensor text records | urlIntel Lab Dataturn11search5; urlWikimedia pageviews dataset docsturn2search1 | MB–GB | Intel Lab Data cho text/sensor sequential records; Wikimedia pageviews là batch text nén theo giờ, hữu ích để test clock-based slicing. citeturn11search5turn36view1 |
| TXT / log | gzip text batches, streaming chunks, partial line / truncated tail detection | urlWikimedia pageviews dataset docsturn2search1; urlLogHub 2.0 Zenodo recordturn11search10 | hourly `.gz`, từ MB trở lên | Pageviews cho batch text `.gz` công khai theo giờ; LogHub 2.0 có nhiều archive log nén để kiểm thử reader và chunking. citeturn36view1turn11search10 |
| Parquet | schema evolution qua tháng / năm, thêm-bớt cột, chuẩn hóa schema | urlNYC TLC Trip Record Dataturn0search0 | monthly files, thường cỡ trăm MB đến >1GB | NYC TLC công bố Parquet hàng tháng và còn nói rõ có thể có thay đổi nhỏ để chuẩn hóa schema qua các năm/dataset. citeturn24view2turn26search3 |
| Parquet | partitioned directories, nested columns, release-to-release drift | urlOpen Targets data downloadsturn26search4 | partitioned directories, từ MB tới nhiều GB | Open Targets phát hành mỗi dataset như một directory partitioned Parquet và có nested information rất hợp để test reader path-based, schema exploration và flattening. citeturn29view0 |
| Avro | writer-reader schema evolution, defaults, aliases, namespace changes | urlApache Avro docsturn27search9; urlApache Avro repositoryturn14search2 | KB–MB | Nguồn công khai thực sự tốt nhất cho Avro vẫn là official examples/test data của chính Apache Avro, vì chúng bám sát behavior compatibility của format. citeturn27search9turn14search2turn14search8 |
| Avro | unions, logical types, nested arrays/maps/records | urlApache Avro weather.avro exampleturn14search0; urlApache Avro logical-type teststurn14search3 | KB–MB | Official repo có schema và test cho logical types, unions và nested structures; realism thấp hơn production feed nhưng rất tốt cho parser compliance. citeturn14search0turn14search3turn14search9 |
| ORC | decimals, timestamps, legacy timezone compatibility | urlApache ORC decimal.orcturn15search0; urlApache ORC timezone issue for example filesturn15search3 | vài KB đến vài trăm KB | Bộ example ORC chính thức có file decimal và thậm chí có case timezone legacy được cộng đồng ORC dùng để kiểm thử compatibility. citeturn15search0turn15search3 |
| ORC | null placement, compression/version differences, stripe-level behavior | urlApache ORC nulls-at-end-snappy.orcturn28search1; urlApache ORC orc-file-11-format.orcturn15search1 | vài chục KB đến vài trăm KB | Official examples của ORC được giữ lại để test compatibility giữa version, layout và codec. citeturn15search1turn28search1turn15search15 |
| XLSX | multi-sheet workbook, metadata tabs, header offset, download-at-once Excel bundle | urlWorld Development Indicators bulk downloadsturn33search2; urlWorld Bank API Excel download docsturn34search4 | archive Excel khoảng 36–80MB nén | WDI là workbook/bundle Excel chính thức, có metadata kèm theo và phát hành nhiều phiên bản phù hợp cho ingest Excel thực tế. citeturn33search10turn34search4turn34search12 |
| XLSX | formulas, merged cells, hidden sheets kiểu “messy spreadsheet” | không tìm thấy dataset phù hợp | không áp dụng | Với nguồn official chất lượng cao, merged cells thường bị tránh chủ động vì accessibility/machine readability; đây là một gap nên test tốt hơn bằng local mutation. citeturn30search8turn30search2 |
| XLSX | Excel date serials, mixed cell types, blanks, business rows | urlUCI Online Retailturn1search3 | 22.6MB | Online Retail là `.xlsx` thật, có transaction datetime, numeric/categorical mix và volume đủ để xem parser Excel xử lý kiểu ô ra sao. citeturn35view0 |
| Fixed-width | column offset misalignment, short/overlong records, alignment rules | urlNOAA GHCN Daily directoryturn18search3; urlNOAA GHCN READMEturn18search0 | `ghcnd-stations.txt` ~11MB; full archive ~3.7GB | GHCN là nguồn fixed-width kinh điển, có tài liệu format chính thức và file inventory/stations đủ để test slicing theo cột. citeturn18search3turn18search0turn17view3 |
| Fixed-width | sign/scale, missing sentinels, domain flags, control-like semantics | urlNOAA GHCN Daily dataset pageturn1search1 | MB–GB | GHCN có nhiều flag/element/domain code trong plain text, rất phù hợp cho kiểm tra sentinel và semantic validation; tuy nhiên corpus control-trailer kiểu mainframe công khai, official thì khó tìm. citeturn17view3 |
| Compressed archives | checksums, multi-file package, zip/gz/tar.gz nesting | urlGDELT Event Files indexturn25search1; urlWikimedia viwiki dump indexturn2search0 | từ vài MB tới nhiều GB | GDELT công bố file size và MD5 trong index; Wikimedia dump index có md5/sha1 cùng rất nhiều kiểu package `.gz`, `.bz2`, `.sql.gz`, `.xml.gz`. citeturn25search1turn36view0 |
| Compressed archives | corrupt compression, partial download, retry/resume failures | không tìm thấy dataset phù hợp | không áp dụng | Public source chính thức thường cung cấp checksum để tránh lỗi chứ không phát hành file hỏng có chủ đích; nên scenario này cần truncate/corrupt local trên sample tải về. citeturn25search1turn36view0 |
| Geospatial structured | OSM node/way/relation, sparse tags, relation depth, country extract theo vùng | urlGeofabrik Vietnam OSM downloadturn5search0; urlOverpass API wikiturn5search1 | country extract từ trăm MB; API sample nhỏ | Geofabrik cho extract nước/vùng ở dạng OSM PBF/GPKG; Overpass cho sample nhỏ theo bbox, rất hợp để test heterogeneity của OSM tags và relation depth. citeturn5search0turn5search1turn5search5 |
| Geospatial structured | GeoJSON FeatureCollection, detail links, bbox, geometry/property variants | urlUSGS GeoJSON feedsturn21search3; urlUSGS Earthquake Catalog APIturn21search7 | KB–MB/feed hoặc query | USGS GeoJSON là nguồn chính thức, format ổn định, có summary/detail feed, `bbox`, `features` và nested `products`, rất tốt cho GeoJSON validation. citeturn22view4turn21search15turn22view5 |

## Checklist tải sample nhỏ cho từng dataset được đề xuất

Các lệnh dưới đây đều đủ nhẹ để kéo **sample nhỏ về local** trước khi bạn quyết định có giữ dataset đó cho MinIO hay không. Tôi ưu tiên `curl`/`wget`, API call, hoặc remote read.

### urlCSVW Test Casesturn6search0

```bash
mkdir -p samples/csvw
curl -L -o samples/csvw/test019.csv https://w3c.github.io/csvw/tests/test019.csv
curl -L -o samples/csvw/tree-ops.tsv https://w3c.github.io/csvw/tests/tree-ops.tsv
curl -L -o samples/csvw/test051.csv https://w3c.github.io/csvw/tests/test051.csv
sed -n '1,10p' samples/csvw/test019.csv
```

### urlcsv-spectrumturn6search1

```bash
git clone --depth=1 https://github.com/max-mapper/csv-spectrum.git
mkdir -p samples/csv-spectrum
cp csv-spectrum/csvs/quotes_and_newlines.csv samples/csv-spectrum/
cp csv-spectrum/csvs/backticks.csv samples/csv-spectrum/ 2>/dev/null || true
sed -n '1,20p' samples/csv-spectrum/quotes_and_newlines.csv
```

### urlGDELT Event Files indexturn25search1 và urlGDELT GKG indexturn25search0

```bash
mkdir -p samples/gdelt
curl -L -o samples/gdelt/events.zip https://data.gdeltproject.org/events/20260506.export.CSV.zip
unzip -p samples/gdelt/events.zip | head -n 5

curl -L -o samples/gdelt/gkg.zip https://data.gdeltproject.org/gkg/20260428.gkg.csv.zip
unzip -p samples/gdelt/gkg.zip | head -n 5
```

### urlJSONTestSuiteturn19search0

```bash
git clone --depth=1 https://github.com/nst/JSONTestSuite.git
find JSONTestSuite/test_parsing -maxdepth 1 | grep -E 'trailing|BOM|utf|comma' | head
sed -n '1,5p' JSONTestSuite/test_parsing/n_object_trailing_comma.json 2>/dev/null || true
```

### urlGH Archiveturn16search0

```bash
mkdir -p samples/gharchive
curl -L -o samples/gharchive/2026-05-06-12.json.gz https://data.gharchive.org/2026-05-06-12.json.gz
gunzip -c samples/gharchive/2026-05-06-12.json.gz | head -n 3
```

### urlopenFDA Drug Event APIturn1search2

```bash
mkdir -p samples/openfda
curl -s -D samples/openfda/headers.txt \
  'https://api.fda.gov/drug/event.json?limit=2' \
  -o samples/openfda/drug_event.json

jq '.results[0]' samples/openfda/drug_event.json
grep -i '^link:' samples/openfda/headers.txt || true
```

Nếu cần đi sâu vào pagination lớn hơn, chạy tiếp với `search_after`; openFDA hỗ trợ cách này và `limit` tối đa 1000, `skip` tối đa 25000. citeturn22view0turn22view1turn31search0

### urlSEC data.sec.gov APIsturn21search5 và urlSEC Developer Resourcesturn0search11

```bash
mkdir -p samples/sec
curl -L \
  -H 'User-Agent: your-name your-email@example.com' \
  -o samples/sec/submissions.json \
  https://data.sec.gov/submissions/CIK0000320193.json

jq '.filings.recent.accessionNumber[:5]' samples/sec/submissions.json
```

Khi gọi lặp nhiều request, giữ dưới guideline fair-access của SEC và luôn gửi `User-Agent`. citeturn17view1turn22view2

### urlWikimedia viwiki dump indexturn2search0 và urlWikimedia pageviews dataset docsturn2search1

```bash
mkdir -p samples/viwiki
curl -L -o samples/viwiki/siteinfo.json.gz \
  https://dumps.wikimedia.org/viwiki/latest/viwiki-latest-siteinfo-namespaces.json.gz
gunzip -c samples/viwiki/siteinfo.json.gz | jq .

curl -L -o samples/viwiki/all_titles.gz \
  https://dumps.wikimedia.org/viwiki/latest/viwiki-latest-all-titles.gz
gunzip -c samples/viwiki/all_titles.gz | head -n 20
```

Pageviews hourly sample:

```bash
mkdir -p samples/pageviews
curl -L -o samples/pageviews/pageviews.gz \
  https://dumps.wikimedia.org/other/pageviews/2026/2026-05/pageviews-20260501-000000.gz
gunzip -c samples/pageviews/pageviews.gz | head -n 20
```

### urlarXiv OAI-PMH metadata accessturn10search2

```bash
mkdir -p samples/arxiv
curl -L -o samples/arxiv/oai.xml \
  'https://oaipmh.arxiv.org/oai?verb=ListRecords&metadataPrefix=oai_dc&from=2026-05-01&until=2026-05-01'
grep -n 'resumptionToken\|record\|identifier' samples/arxiv/oai.xml | head -n 20
```

### urlLogHub repositoryturn11search1

```bash
git clone --depth=1 https://github.com/logpai/loghub.git
find loghub -type f | grep -E 'Apache|HDFS|Spark|BGL|Hadoop' | head -n 20
```

### urlNYC TLC Trip Record Dataturn0search0

Không cần tải full file tháng để “xem mặt dữ liệu”; đọc sample từ remote Parquet bằng DuckDB là nhanh nhất:

```bash
duckdb -c "
SELECT *
FROM read_parquet('https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2026-01.parquet')
LIMIT 10;
"
```

Nếu muốn chỉ lưu sample cục bộ:

```bash
duckdb -c "
COPY (
  SELECT *
  FROM read_parquet('https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2026-01.parquet')
  LIMIT 1000
) TO 'samples/nyc_tlc_sample.parquet' (FORMAT PARQUET);
"
```

### urlOpen Targets data downloadsturn26search4

```bash
mkdir -p samples/opentargets
wget --recursive --no-parent --no-host-directories --cut-dirs 8 \
  -P samples/opentargets \
  https://ftp.ebi.ac.uk/pub/databases/opentargets/platform/25.03/output/disease
find samples/opentargets -name '*.parquet' | head
```

Nếu chỉ muốn đọc remote mà không tải toàn bộ:

```bash
duckdb -c "
SELECT *
FROM read_parquet('https://ftp.ebi.ac.uk/pub/databases/opentargets/platform/25.03/output/disease/*.parquet')
LIMIT 20;
"
```

### urlApache Avro repositoryturn14search2

```bash
git clone --depth=1 https://github.com/apache/avro.git
find avro/share/test -type f | grep -E '\.avro$|\.avsc$|\.avpr$' | head -n 20
```

### urlApache ORC examplesturn15search2

```bash
git clone --depth=1 https://github.com/apache/orc.git
find orc/examples -type f | grep '\.orc$' | head -n 20
```

Nếu có `orc-tools` hoặc Spark local, bạn có thể xem schema/meta ngay; nếu chưa có, chỉ cần giữ sample file là đủ cho vòng review đầu.

### urlWorld Development Indicators bulk downloadsturn33search2

Sample Excel trực tiếp từ API của World Bank:

```bash
mkdir -p samples/worldbank
curl -L -o samples/worldbank/pop_india.xls \
  'https://api.worldbank.org/v2/country/ind/indicator/SI.POV.DDAY?source=2&downloadformat=excel'
ls -lh samples/worldbank/pop_india.xls
```

Nếu bạn muốn workbook/tables thay vì indicator API, tải thủ công từ DataBank/WDI tables là hợp lý hơn. World Bank cũng nói dữ liệu được dùng tự do với hạn chế tối thiểu. citeturn34search4turn34search12

### urlUCI Online Retailturn1search3

Trang UCI có nút download trực tiếp; nếu bạn muốn scriptable path ổn định hơn, dùng chính package mà UCI khuyến nghị:

```bash
python -m venv .venv && source .venv/bin/activate
pip install ucimlrepo pandas openpyxl
python - <<'PY'
from ucimlrepo import fetch_ucirepo
ds = fetch_ucirepo(id=352)
print(ds.data.features.head())
PY
```

### urlNOAA GHCN Daily directoryturn18search3

```bash
mkdir -p samples/ghcn
curl -L -o samples/ghcn/readme.txt https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt
curl -L -o samples/ghcn/stations.txt https://www.ncei.noaa.gov/pub/data/ghcn/daily/ghcnd-stations.txt
head -n 20 samples/ghcn/stations.txt
```

Đây là cách tốt để xem fixed-width inventory trước; sau đó mới quyết định có kéo các file `.dly` theo station hay whole archive `ghcnd_all.tar.gz`. citeturn18search3turn18search0

### urlGeofabrik Vietnam OSM downloadturn5search0, urlOverpass API wikiturn5search1 và urlUSGS GeoJSON feedsturn21search3

Sample OSM cực nhỏ qua Overpass:

```bash
mkdir -p samples/osm
curl -G 'https://overpass-api.de/api/interpreter' \
  --data-urlencode 'data=[out:json];node(21.020,105.800,21.030,105.810);out 20;' \
  -o samples/osm/hanoi_nodes.json
jq '.elements[:3]' samples/osm/hanoi_nodes.json
```

Sample GeoJSON từ USGS:

```bash
mkdir -p samples/usgs
curl -L -o samples/usgs/all_day.geojson \
  https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson
jq '.features[0]' samples/usgs/all_day.geojson
```

## Khuyến nghị chốt bộ seed dataset cho vòng kiểm thử đầu tiên

Nếu bạn muốn đi theo hướng **ít nguồn nhưng cover rộng**, tôi khuyên chốt trước bộ hạt giống sau:

**Bộ lõi thực chiến**
- urlGDELT Event Filesturn25search1 cho CSV/tabular cỡ lớn, file nén, timestamped snapshots. citeturn24view0turn25search1
- urlGH Archiveturn16search0 cho JSONL hourly chunks và event schema drift. citeturn24view3
- urlopenFDA Drug Event APIturn1search2 và urlSEC data.sec.gov APIsturn21search5 cho JSON nested + pagination/rate-limit/bulk API scenarios. citeturn22view0turn22view1turn17view1turn22view2
- urlWikimedia viwiki dump indexturn2search0 + urlWikimedia pageviews dataset docsturn2search1 cho XML lớn, text gzip theo giờ và checksum handling. citeturn36view0turn36view1
- urlNYC TLC Trip Record Dataturn0search0 + urlOpen Targets data downloadsturn26search4 cho Parquet schema evolution, partitioning và nested columns. citeturn24view2turn29view0
- urlNOAA GHCN Dailyturn1search1 cho fixed-width/text inventory và archive dạng lớn. citeturn17view3turn18search3
- urlUSGS GeoJSON feedsturn21search3 + urlGeofabrik Vietnam OSM downloadturn5search0 cho geospatial structured. citeturn22view4turn5search0
- urlUCI Online Retailturn1search3 + urlWorld Development Indicators bulk downloadsturn33search2 cho Excel workbook ingestion. citeturn35view0turn33search10

**Bộ lõi conformance**
- urlCSVW Test Casesturn6search0 cho CSV parser edge cases. citeturn7view0turn8view3
- urlJSONTestSuiteturn19search0 cho malformed JSON/trailing commas/BOM. citeturn19search0
- urlApache Avro docs and examplesturn27search9 cho Avro schema evolution và logical-type coverage. citeturn27search9turn14search3
- urlApache ORC examplesturn15search2 cho ORC compatibility cases. citeturn15search0turn15search1turn28search1
- urlW3C XML Schema test suiteturn20search1 cho XML validation cases. citeturn20search1

Nếu phải ưu tiên còn **8 nguồn đầu tiên** để làm nhanh, tôi sẽ lấy: **GDELT, GH Archive, openFDA, SEC, viwiki dump + pageviews, NYC TLC, NOAA GHCN, USGS/OSM Vietnam, UCI Online Retail**. Chỉ riêng bộ này đã cover được phần lớn flow ingestion quan trọng: CSV lớn/nén, JSONL streaming, JSON API, XML dump, Parquet monthly drift, fixed-width, geospatial structured, và Excel workbook. citeturn25search1turn24view3turn17view2turn22view2turn36view0turn36view1turn24view2turn17view3turn22view4turn5search0turn35view0

## Open questions và giới hạn

Phần còn thiếu không phải do thiếu ý tưởng taxonomy, mà do thị trường open data công khai hiện nay **không thực sự nuôi sẵn** một số failure mode đặc thù. Tôi không thấy một corpus official đủ tốt cho các ca: **archive intentionally corrupt**, **partial-download có chủ đích**, **heavy-CDATА malformed XML**, **Excel workbook xấu kiểu merged cells/hidden sheets/formulas nhưng vẫn là nguồn chính thức ưu tiên**, và **fixed-width trailer/control total mainframe-style**. Với các ca này, phương án hợp lý nhất là lấy **sample thật** từ các nguồn ở trên rồi tạo lỗi cục bộ bằng truncate, recompress lỗi, chèn merged cell, hoặc cắt dở file trong harness test của bạn. Riêng với Excel, đây còn phù hợp với thực tế là nhiều nhà xuất bản thống kê chính thức hiện chủ động tránh merged cells vì accessibility/machine readability. citeturn30search8turn30search2turn25search1turn36view0