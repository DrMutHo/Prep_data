# Diễn Giải Chi Tiết Các Kịch Bản Data Quality

Tài liệu này diễn giải từng kịch bản theo hướng dùng để báo cáo và thảo luận thiết kế. Các ví dụ `Violation` là ví dụ minh họa failure mode cần phát hiện, không phải dữ liệu synthetic được đưa vào sample raw.

### CSV - Dialect & Layout

Kịch bản này tập trung vào việc parser có hiểu đúng format vật lý của file CSV hay không. CSV nhìn đơn giản nhưng trong thực tế có nhiều biến thể: delimiter là dấu phẩy, tab, chấm phẩy; có hoặc không có header; có dòng comment/metadata trước header; có BOM ẩn ở đầu file; hoặc mỗi source quy ước null/empty khác nhau.

**Trường hợp đúng**

Parser nhận diện delimiter là dấu phẩy, dòng đầu tiên là header, và mỗi data row có đúng 3 cột.

```csv
id,name,age
1,Khoa,21
2,Linh,22
```

Với TSV, parser cũng phải đổi delimiter sang tab thay vì ép dùng dấu phẩy:

```text
id	name	age
1	Khoa	21
2	Linh	22
```

**Trường hợp vi phạm**

File dùng dấu chấm phẩy nhưng parser vẫn mặc định delimiter là dấu phẩy. Kết quả là mỗi dòng bị đọc thành 1 cột duy nhất, schema inference sai ngay từ Bronze.

```csv
id;name;age
1;Khoa;21
2;Linh;22
```

Một lỗi khác là BOM ở đầu file làm tên cột đầu tiên bị biến thành `ï»¿id` hoặc `﻿id`:

```text
﻿id,name,age
1,Khoa,21
```

**DQ checks nên chạy**

- Detect delimiter candidate và field-count distribution.
- Kiểm tra header có tồn tại không, header có bị BOM không.
- Kiểm tra số cột mỗi dòng có ổn định không.
- Ghi lại dialect metadata để replay ingestion đúng format.

### CSV - Quoted Field, Embedded Separator, Embedded Newline

Kịch bản này kiểm tra parser có tuân thủ quote rule của CSV hay không. Dấu phẩy hoặc newline nằm trong cặp double quote phải được hiểu là nội dung của một field, không phải delimiter hoặc record boundary.

**Trường hợp đúng**

Cột `note` có dấu phẩy nhưng vẫn là một field duy nhất:

```csv
id,note,amount
1,"paid late, needs review",120
2,"normal",80
```

Field có newline nội bộ vẫn thuộc cùng một record:

```csv
id,comment
1,"line one
line two"
2,"single line"
```

**Trường hợp vi phạm**

Parser tách `"paid late, needs review"` thành 2 cột, khiến row có 4 cột thay vì 3. Hoặc parser coi newline trong quote là record mới, làm row count tăng giả.

```text
Expected columns: 3
Parsed row: [1, "paid late", "needs review", 120]
```

**DQ checks nên chạy**

- Parse bằng CSV library chuẩn thay vì split string thủ công.
- So sánh physical line count với logical record count.
- Đếm file/row có quoted newline.
- Flag row có field count lệch sau parsing.

### CSV - Semantics, Encoding, Large Compressed Snapshot

Đây là nhóm CSV sản xuất thực tế, không chỉ là test case nhỏ. Mục tiêu là kiểm tra data có row shape ổn định, có ký tự quốc tế, có timestamp/event fields, và có thể đến từ archive nén.

**Trường hợp đúng**

1,000 dòng đều có cùng số field, ví dụ 58 field. Các dòng có ký tự non-ASCII vẫn decode được.

```text
field_count_distribution={58: 1000}
non_ascii_lines=23/1000
```

**Trường hợp vi phạm**

Một số dòng có 57 hoặc 59 field vì delimiter trong text không được quote đúng, hoặc decode sai làm hỏng ký tự quốc tế.

```text
field_count_distribution={58: 991, 57: 6, 59: 3}
```

**DQ checks nên chạy**

- Field-count distribution theo batch.
- Encoding/Unicode replacement character count.
- Timestamp/date field parse rate.
- Kiểm tra archive tải xuống trước khi extract.

### JSON - Syntax Validity

JSON parser phải phân biệt rõ file hợp lệ và file sai cú pháp. Đây là lớp kiểm tra đầu tiên trước khi nói đến schema hay business rules.

**Trường hợp đúng**

JSON hợp lệ:

```json
{"id": 1, "name": "Khoa", "active": true}
```

Array hợp lệ:

```json
[{"id": 1}, {"id": 2}]
```

**Trường hợp vi phạm**

Trailing comma không hợp lệ theo JSON chuẩn:

```json
{"id": 1, "name": "Khoa",}
```

Thiếu dấu phẩy giữa các phần tử:

```json
[true false]
```

**DQ checks nên chạy**

- Parse validity rate.
- Phân loại lỗi syntax theo file.
- Kiểm tra BOM/unicode edge case.
- Không auto-fix JSON sai nếu mục tiêu là raw Bronze fidelity.

### JSON - Nested Structure, Missing Keys, Optional Arrays

JSON API thực tế thường có object lồng nhau và array có độ dài khác nhau theo record. Validator không được giả định mọi record có cùng key hoặc cùng số phần tử array.

**Trường hợp đúng**

Một record có nhiều thuốc và nhiều phản ứng:

```json
{
  "patient": {
    "drug": [{"medicinalproduct": "A"}, {"medicinalproduct": "B"}],
    "reaction": [{"reactionmeddrapt": "NAUSEA"}]
  }
}
```

Record khác có ít key hơn nhưng vẫn hợp lệ vì field optional:

```json
{"patient": {"drug": [{"medicinalproduct": "A"}]}}
```

**Trường hợp vi phạm**

Pipeline flatten theo index cố định `drug[0]` rồi bỏ qua `drug[1..n]`, hoặc bắt buộc `reaction` luôn tồn tại.

**DQ checks nên chạy**

- Nested depth.
- Keyset distribution.
- Array cardinality distribution.
- Missing optional vs missing required key.

### JSON/API + IDX - Array Alignment And Pipe-Delimited Index

SEC có JSON API với nhiều array song song và file IDX dạng text có delimiter `|`. Kịch bản này kiểm tra API response và index text có align đúng hay không.

**Trường hợp đúng**

Các array trong `filings.recent` cùng độ dài:

```json
{
  "form": ["10-K", "8-K"],
  "filingDate": ["2026-01-01", "2026-01-15"],
  "accessionNumber": ["0001", "0002"]
}
```

IDX row có đúng 5 field:

```text
CIK|Company Name|Form Type|Date Filed|Filename
320193|APPLE INC|10-K|2026-01-01|edgar/data/...
```

**Trường hợp vi phạm**

`form` có 1000 phần tử nhưng `filingDate` chỉ có 999, hoặc IDX row thiếu delimiter làm filename bị lệch cột.

**DQ checks nên chạy**

- Array length alignment.
- Pipe-delimited field count.
- Date parse rate.
- Duplicate accession number.

### JSONL - Event Stream, Payload Drift

JSONL là stream nhiều JSON object, mỗi dòng là một event độc lập. Với GH Archive, `payload` thay đổi theo `type`, nên schema variation là hành vi bình thường chứ không phải luôn là lỗi.

**Trường hợp đúng**

```jsonl
{"id":"1","type":"PushEvent","payload":{"commits":[]}}
{"id":"2","type":"IssuesEvent","payload":{"action":"opened","issue":{}}}
```

**Trường hợp vi phạm**

Validator ép mọi `payload` phải có `commits`, khiến `IssuesEvent` fail sai. Hoặc file có duplicate `id` trong cùng batch.

**DQ checks nên chạy**

- JSONL parse rate theo dòng.
- Event type distribution.
- Payload keyset distribution theo event type.
- Duplicate event id.

### XML - Attributes, Escaped HTML, Nullable Attributes

Stack Exchange dump dùng XML row attributes. Nội dung bài viết trong `Body` thường là escaped HTML, không phải XML node con thực sự.

**Trường hợp đúng**

```xml
<row Id="1" PostTypeId="1" Body="&lt;p&gt;Hello&lt;/p&gt;" OwnerUserId="10" />
<row Id="2" PostTypeId="1" Body="&lt;p&gt;Anonymous&lt;/p&gt;" />
```

Row thứ hai thiếu `OwnerUserId` nhưng có thể vẫn hợp lệ vì user đã bị xóa hoặc anonymous.

**Trường hợp vi phạm**

Parser cố parse `Body` như XML thật và fail, hoặc coi thiếu `OwnerUserId` là fatal error.

**DQ checks nên chạy**

- XML parseability.
- Attribute key distribution.
- Missing optional attributes.
- Escaped HTML/body detection.

### XML - Namespace And OAI-PMH Envelope

XML namespace làm tag không còn là `record` thuần mà thường có dạng `{namespace}record`. Parser phải namespace-aware.

**Trường hợp đúng**

```xml
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">
  <ListRecords>
    <record><header><identifier>oai:arXiv.org:1234</identifier></header></record>
  </ListRecords>
</OAI-PMH>
```

**Trường hợp vi phạm**

Code gọi `findall(".//record")` và trả 0 record vì tag thực tế là `{http://www.openarchives.org/OAI/2.0/}record`.

**DQ checks nên chạy**

- Namespace count.
- Record/error envelope count.
- XML parseability.
- Prefix/schema handling.

### TXT/log - Gzip Text Batch, Field Count, Unicode

Pageviews là structured text log nén gzip. Mỗi dòng thường có 4 field: project, page title, count, bytes.

**Trường hợp đúng**

```text
en Main_Page 120 100000
vi Hà_Nội 50 20000
```

**Trường hợp vi phạm**

Decode sai encoding làm `Hà_Nội` bị hỏng, hoặc parser split title/field sai khiến dòng không còn 4 field.

**DQ checks nên chạy**

- Gzip stream read.
- Field-count distribution.
- Unicode/non-ASCII line count.
- Numeric parse rate cho count/bytes.

### TXT/log - Timestamp, Level, Message Template

Log parsing cần tách được timestamp, log level và message tail nhưng vẫn chấp nhận message thay đổi tự do.

**Trường hợp đúng**

```text
[Fri Dec 01 00:00:01 2005] [error] client denied by server configuration: /var/www
[Fri Dec 01 00:00:02 2005] [notice] Apache configured -- resuming normal operations
```

**Trường hợp vi phạm**

Regex chỉ match `[error]` nên bỏ mất `[notice]`, hoặc message có dấu `:` làm parser cắt sai.

**DQ checks nên chạy**

- Parse success/failure rate.
- Level distribution.
- Timestamp parse rate.
- Message template diversity.

### Parquet - Schema, Type, Range/Outlier

Parquet có schema typed columns. DQ không chỉ kiểm tra đọc được file mà còn kiểm tra kiểu dữ liệu và range bất thường.

**Trường hợp đúng**

```text
trip_distance: double
fare_amount: double
tpep_pickup_datetime: timestamp
```

Các outlier như `fare_amount < 0` hoặc `trip_distance = 0` được flag để profiling.

**Trường hợp vi phạm**

Reader ép timestamp/numeric thành string, hoặc không thống kê negative fare nên bỏ sót refund/anomaly.

**DQ checks nên chạy**

- Schema/type validation.
- Null rate.
- Numeric range/outlier.
- Date order pickup/dropoff.

### Parquet - Nested Columns, Remote Selective Read

Dataset Parquet hiện đại có thể chứa list/struct/map. Nếu pipeline chỉ hỗ trợ flat table, nhiều thông tin quan trọng sẽ mất.

**Trường hợp đúng**

```text
id: string
parents: list<string>
children: list<string>
synonyms: list<struct<...>>
```

**Trường hợp vi phạm**

Ingestion tự drop `parents`, `children`, `synonyms` vì không flatten được, nhưng report vẫn claim schema đầy đủ.

**DQ checks nên chạy**

- Nested column count.
- Schema preservation.
- Selective sample row count.
- Flatten/drop field audit.

### Avro - Writer Schema, Union, Logical Type

Avro là schema-first object container format. File data đúng phải có writer schema và record payload, không chỉ có schema `.avsc`.

**Trường hợp đúng**

```json
{
  "type": "record",
  "name": "User",
  "fields": [
    {"name": "id", "type": "long"},
    {"name": "email", "type": ["null", "string"], "default": null}
  ]
}
```

File `.avro` chứa records tương ứng và reader đọc được writer schema.

**Trường hợp vi phạm**

Chỉ tải được `.avsc` mà không có `.avro`, tức là có schema nhưng không có record data để verify. Hoặc schema mới thêm field nhưng không có `default`, làm reader cũ fail.

**DQ checks nên chạy**

- Object container magic/header.
- Writer schema fields.
- Union/nullability fields.
- Logical type and default compatibility.

### ORC - Columnar Binary Compatibility

ORC là columnar binary format. DQ cần kiểm tra reader đọc được schema, row count, nested/decimal/timestamp fields.

**Trường hợp đúng**

```text
rows=7500
decimal1: decimal128(38, 6)
ts: timestamp
middle: struct<list: list<...>>
```

**Trường hợp vi phạm**

Reader không hỗ trợ variant ORC đang dùng, đọc sai timestamp do timezone/legacy setting, hoặc mất decimal precision.

**DQ checks nên chạy**

- ORC read compatibility.
- Schema and row count.
- Decimal/timestamp type detection.
- Nested type detection.

### XLS/XLSX - Workbook Structure

Excel thường không giống CSV phẳng. Workbook có nhiều sheet, metadata sheet, header offset, blank cells và kiểu dữ liệu trộn.

**Trường hợp đúng**

Workbook có các sheet:

```text
Data
Metadata - Countries
Metadata - Indicators
```

Pipeline nhận diện sheet chính, không nhầm metadata rows thành data header.

**Trường hợp vi phạm**

Parser đọc dòng title/metadata làm header nên tạo cột `Unnamed: 0`, `Unnamed: 1`, hoặc bỏ qua sheet metadata cần cho mô tả indicator.

**DQ checks nên chạy**

- Sheet count.
- Header offset/profile preview.
- Blank cell rate.
- Mixed cell type per column.

### XLSX - Transactional Cell Semantics

Excel transactional data cần kiểm tra date parsing, numeric fields, missing business keys, duplicate-like invoices và negative quantity/cancel orders nếu có trong raw data.

**Trường hợp đúng**

```text
InvoiceNo | StockCode | Quantity | InvoiceDate          | UnitPrice | CustomerID
536365    | 85123A    | 6        | 2010-12-01 08:26:00  | 2.55      | 17850
```

**Trường hợp vi phạm**

`InvoiceDate` bị đọc thành string, `CustomerID` blank bị bỏ qua không thống kê, hoặc `Quantity < 0` không được flag là cancel/refund candidate.

**DQ checks nên chạy**

- Date parse rate.
- Missing CustomerID rate.
- Duplicate invoice/item lines.
- Negative quantity/unit price range.

### Fixed-width - Offsets, Sentinel Missing Values

Fixed-width không dùng delimiter. Ý nghĩa của field nằm ở vị trí ký tự. Nếu dùng `split()` sẽ phá layout.

**Trường hợp đúng**

```text
VM000048900202601TMAX  123  ...
```

Parser lấy station id, year/month, element code, daily values theo offset cố định. Sentinel `-9999` được hiểu là missing.

**Trường hợp vi phạm**

Dùng whitespace split làm mất vị trí ngày, hoặc coi `-9999` là nhiệt độ thật khiến range check sai nghiêm trọng.

**DQ checks nên chạy**

- Line length distribution.
- Offset extraction.
- Sentinel missing marker count.
- Element code distribution.

### Compressed Archive - Integrity And Safe Extraction

Với file nén, DQ/Safety phải kiểm tra archive trước khi extract. Mục tiêu là tránh corrupt archive, path traversal và executable payload.

**Trường hợp đúng**

```text
20260506.export.CSV.zip
members=['20260506.export.CSV']
executable_like=[]
path_traversal_like=[]
```

**Trường hợp vi phạm**

Archive có member nguy hiểm:

```text
../overwrite.csv
scripts/run.sh
malware.exe
```

**DQ checks nên chạy**

- Archive open/testzip.
- Member listing.
- Path traversal detection.
- Dangerous suffix/executable magic detection.

### GeoJSON - FeatureCollection, Geometry, Properties

GeoJSON cần kiểm tra cấu trúc geospatial: top-level type, features, geometry, coordinates và properties.

**Trường hợp đúng**

```json
{
  "type": "FeatureCollection",
  "features": [
    {"type": "Feature", "geometry": {"type": "Point", "coordinates": [105.8, 21.0]}, "properties": {"mag": 2.1}}
  ]
}
```

**Trường hợp vi phạm**

Feature thiếu geometry, coordinates đảo lat/lon hoặc nằm ngoài range, hoặc properties keyset thiếu field quan trọng.

**DQ checks nên chạy**

- Feature count.
- Geometry type distribution.
- Missing geometry count.
- Coordinate range validation.

### OSM JSON - Node, Way, Relation, Sparse Tags

OSM không phải mọi element đều giống nhau. Node có lat/lon, way có danh sách node refs, relation có members. Tags cũng rất thưa.

**Trường hợp đúng**

```json
{"type": "node", "id": 1, "lat": 21.03, "lon": 105.85, "tags": {"amenity": "cafe"}}
{"type": "way", "id": 2, "nodes": [1, 3, 4], "tags": {"highway": "residential"}}
{"type": "relation", "id": 3, "members": [], "tags": {"type": "route"}}
```

**Trường hợp vi phạm**

Pipeline bắt mọi element phải có `lat/lon`, làm `way` và `relation` fail sai. Hoặc bắt mọi element phải có `tags`, trong khi OSM raw thường có rất nhiều node geometry không tags.

**DQ checks nên chạy**

- Element type distribution.
- Tagged vs missing-tags ratio.
- Node lat/lon completeness.
- Way/relation reference/member checks.
