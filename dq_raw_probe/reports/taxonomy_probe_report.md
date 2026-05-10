# Báo Cáo Taxonomy Probe

Báo cáo này được sinh từ `prep_data.md` và các local probe samples. Nguyên tắc là chỉ dùng raw public/official samples, không mutation, không synthetic corruption, và không claim coverage nếu không có measured evidence.

Security note: probe này giúp giảm rủi ro nhưng không thể chứng minh tuyệt đối rằng public file là vô hại. Pipeline chỉ tải từ allowlisted public/official/credible hosts, reject unknown hosts và unsafe redirects, giữ sample nhỏ, không execute downloaded files, và scan output để tìm dangerous suffixes, executable magic, corrupt archives, archive path traversal trước khi verification.

## Tóm Tắt Coverage Theo Data Type

| Data type | Verified | Partial | Not covered | Failed | Dataset leaves |
|---|---:|---:|---:|---:|---:|
| Avro | 0 | 0 | 0 | 1 | 1 |
| CSV | 3 | 0 | 0 | 0 | 3 |
| Compressed archives | 1 | 0 | 0 | 0 | 1 |
| Fixed-width | 1 | 0 | 0 | 0 | 1 |
| Geospatial structured | 2 | 0 | 0 | 0 | 2 |
| JSON / JSONL | 4 | 0 | 0 | 0 | 4 |
| ORC | 1 | 0 | 0 | 0 | 1 |
| Parquet | 2 | 0 | 0 | 0 | 2 |
| TXT / log | 2 | 0 | 0 | 0 | 2 |
| XLSX | 2 | 0 | 0 | 0 | 2 |
| XML | 1 | 0 | 0 | 1 | 2 |

## Giải Thích Scenario

Phần này giải thích ý nghĩa của từng kịch bản DQ trong cây `data type -> scenario -> dataset`. Mỗi dòng có thêm ví dụ `Pass` và `Violation` để khi báo cáo có thể nói rõ hệ thống cần phát hiện điều gì. Các ví dụ này là mô tả kỳ vọng kiểm tra, không phải dữ liệu synthetic được thêm vào sample.

| Data type | Scenario group | Scenario | Ý nghĩa | Ví dụ Pass | Ví dụ Violation |
|---|---|---|---|---|---|
| CSV | Dialect & layout | delimiter/header/encoding/BOM; comment rows; header absent | CSV dialect/layout nghĩa là kiểm tra parser có xử lý đúng delimiter, header, comment/header-offset, TSV vs CSV, và row shape khác nhau hay không. | Parser đọc đúng CSV/TSV theo delimiter thật, nhận diện comment/header rule, các dòng data ra đúng số cột kỳ vọng. | Dùng sai delimiter làm cả dòng TSV thành 1 cột, hoặc coi comment/header metadata là data row khiến row count/schema sai. |
| CSV | Dialect & layout | quoted field/newline/embedded separator | CSV quoted edge cases nghĩa là kiểm tra dấu phẩy hoặc newline nằm bên trong dấu quote có làm lệch dòng/lệch cột hay không. | Field có dấu phẩy hoặc newline trong quote vẫn được giữ là một field, không làm tăng số dòng/cột sai. | Parser split newline bên trong quote thành record mới, hoặc split dấu phẩy trong quote thành cột mới. |
| CSV | Semantics | mixed types; timestamp fields; large compressed CSV snapshot | CSV semantics nghĩa là kiểm tra dữ liệu CSV sản xuất thực tế có ổn định số cột, có ký tự non-ASCII, timestamp/field nghiệp vụ và input nén lớn hay không. | 1,000 dòng GDELT đều giữ field count ổn định, vẫn đọc được ký tự non-ASCII và các field thời gian/sự kiện. | Một số dòng lệch số cột, encoding lỗi làm mất ký tự quốc tế, hoặc timestamp/event field không parse được. |
| JSON / JSONL | Syntax | malformed JSON; trailing comma; BOM/unicode parser cases | JSON syntax nghĩa là phân biệt file JSON hợp lệ, file JSON cố ý sai cú pháp, BOM/unicode edge case mà không tự sửa dữ liệu. | JSON hợp lệ parse thành công; JSON cố ý sai như trailing comma hoặc thiếu dấu phẩy bị reject rõ ràng. | Parser âm thầm chấp nhận JSON sai cú pháp, hoặc reject file JSON hợp lệ vì BOM/unicode edge case. |
| JSON / JSONL | Structure | missing keys; nested arrays; optional objects | Nested JSON structure nghĩa là kiểm tra object/array lồng nhau, key tùy chọn, số lượng phần tử trong mảng thay đổi theo record. | Record có patient object, drug[]/reaction[] lồng nhau, số phần tử array và optional keys thay đổi nhưng vẫn infer/validate được. | Pipeline giả định mỗi record chỉ có một drug/reaction hoặc coi optional missing key là lỗi fatal. |
| JSON / JSONL | Transport | API JSON; array alignment; pipe-delimited index; date validation | API JSON/IDX transport nghĩa là kiểm tra JSON API nhiều array có cùng độ dài, index text pipe-delimited có đủ field, và date/index parse ổn định. | Các array trong filings.recent có cùng độ dài và daily index IDX tách được đúng 5 field pipe-delimited. | Một array dài/ngắn khác các array còn lại, hoặc dòng IDX thiếu field khiến accession/date mapping sai. |
| JSON / JSONL | Structure | JSONL streaming; event type drift; payload schema variation | JSONL event drift nghĩa là kiểm tra stream event có nhiều event type, payload schema thay đổi theo type và không duplicate event id trong sample. | JSONL đọc từng event độc lập; nhiều event type có payload keyset khác nhau nhưng vẫn được thống kê đúng. | Validator áp một schema payload duy nhất cho mọi event type, làm PushEvent pass nhưng PullRequestEvent/IssuesEvent fail sai. |
| XML | Content | XML row attributes; escaped markup; embedded HTML text; nullable attributes | XML content nghĩa là kiểm tra XML dạng row attributes, text HTML đã escape, attribute nullable/missing trong raw dump. | XML row attributes parse được, Body chứa escaped HTML, attribute như OwnerUserId có thể missing nhưng record vẫn hợp lệ. | Parser coi escaped HTML trong Body là XML node thật, hoặc bắt mọi row phải có OwnerUserId. |
| XML | Validation | namespaces; OAI-PMH envelope; schema/prefix handling | XML validation/namespace nghĩa là kiểm tra XML envelope có namespace/prefix/schema-like structure, record hoặc error envelope hợp lệ. | Parser xử lý namespace/prefix của OAI-PMH và đọc được record hoặc error envelope hợp lệ. | Code tìm tag record không kèm namespace nên báo 0 records dù XML hợp lệ. |
| TXT / log | Streaming | gzip text batches; field-count validation; Unicode title handling | Text gzip log streaming nghĩa là kiểm tra file text nén theo batch có số field ổn định và xử lý Unicode title. | Mỗi dòng pageviews có 4 field chính; title Unicode không làm vỡ encoding hoặc field count. | Decode sai encoding làm mất ký tự Unicode, hoặc split text không đúng khiến count/bytes bị lệch cột. |
| TXT / log | Layout | heterogeneous templates; log levels; timestamp extraction; free-text tails | Log layout nghĩa là kiểm tra dòng log parse được timestamp/level/message, có nhiều template/log level và free-text tail. | Mỗi dòng log parse được timestamp/level/message; nhiều log level và message template được giữ lại để phân tích. | Regex quá cứng làm fail khi message tail thay đổi, hoặc bỏ mất log level nên không phân loại severity được. |
| Parquet | Schema | schema/type validation; numeric outliers; month file sample | Parquet schema/range nghĩa là kiểm tra schema typed columnar và các tín hiệu DQ như giá trị âm, zero distance, zero passenger. | Parquet đọc đúng schema typed columns và flag được tín hiệu DQ như fare âm, trip_distance bằng 0, passenger_count bằng 0. | Reader ép mọi cột thành string hoặc bỏ qua outlier nên không phát hiện negative fare/zero distance. |
| Parquet | Layout | partitioned directory; remote selective read; nested columns | Parquet layout/nested nghĩa là kiểm tra đọc selective từ dataset Parquet public và phát hiện cột list/struct/map. | Parquet nested columns như list/struct đọc được, sample selective vẫn giữ schema nested. | Pipeline flatten/drop nested fields mà không ghi nhận, làm mất parents/children/synonyms. |
| Avro | Compatibility | object container file; writer schema; complex/union/logical fields if present | Avro compatibility nghĩa là kiểm tra object container file có writer schema, union/logical/nested field để phục vụ schema evolution. | Avro object container có writer schema, records, union/logical/nested fields để test schema evolution. | Chỉ có .avsc schema file nhưng không có record data, hoặc reader schema thiếu default khi field mới xuất hiện. |
| ORC | Compatibility | decimals/timestamps/null placement; stripes/compression/version examples | ORC compatibility nghĩa là kiểm tra schema ORC, decimal/timestamp/nested fields và khả năng reader đọc file columnar binary. | ORC reader đọc được schema có decimal/timestamp/nested type và row count hợp lệ. | Reader không hỗ trợ file ORC đang dùng, hoặc đọc sai decimal/timestamp vì compatibility/timezone issue. |
| XLSX | Workbook structure | workbook sheets; header offset; blank cells; mixed cell types/date serials | Excel workbook structure nghĩa là kiểm tra workbook nhiều sheet, header offset, blank cells, và mixed cell types trong preview. | Workbook nhiều sheet, có header offset/blank cells/mixed cell types nhưng vẫn preview và profile được. | Đọc nhầm dòng metadata làm header chính, hoặc bỏ qua sheet metadata nên schema/report sai. |
| XLSX | Cell semantics | date parsing; blanks; mixed business rows; duplicates | Excel cell semantics nghĩa là kiểm tra workbook transactional có mixed types/date/cell blanks/duplicate-like business rows. | Excel transactional data parse được InvoiceDate, numeric fields, mixed business rows và blank/duplicate-like records. | Date bị giữ thành string không validate được, hoặc blank CustomerID/duplicate invoice bị bỏ qua. |
| Fixed-width | Layout | column offsets; fixed line length; missing sentinels; domain flags | Fixed-width layout nghĩa là kiểm tra dòng có độ dài cố định, offset element code, sentinel missing value và domain flags. | Fixed-width line giữ đúng độ dài và offsets; sentinel -9999 được nhận diện là missing marker. | Dùng split whitespace làm mất vị trí offset, hoặc coi -9999 là giá trị đo thật. |
| Compressed archives | Integrity | zip member listing; checksum where available; path traversal/executable check | Compressed archive integrity nghĩa là kiểm tra archive có member hợp lệ, không path traversal, không executable/script payload. | Archive mở được, member list hợp lệ, không có path traversal hoặc executable/script payload. | Archive chứa member kiểu ../evil hoặc .sh/.exe nhưng extractor vẫn giải nén không kiểm tra. |
| Geospatial structured | GeoJSON family | FeatureCollection; geometry variants; properties; bbox/detail-style fields | GeoJSON nghĩa là kiểm tra FeatureCollection, geometry type, properties keyset, missing geometry và bbox/detail fields nếu có. | GeoJSON là FeatureCollection, mỗi feature có geometry/properties và tọa độ hợp lệ. | Feature thiếu geometry, geometry type ngoài whitelist, hoặc tọa độ nằm ngoài range lat/lon. |
| Geospatial structured | OSM family | node/way/relation; sparse tags; relation depth | OSM structured geospatial nghĩa là kiểm tra node/way/relation, sparse tags, missing tags và lat/lon cho node. | OSM sample có node/way/relation, tags thưa, node có lat/lon; validator không bắt mọi element phải giống nhau. | Pipeline giả định mọi element đều là node có lat/lon hoặc mọi element đều có tags. |

## Diễn Giải Chi Tiết Kịch Bản

Phần này viết chi tiết hơn theo từng scenario để có thể dùng khi trình bày với nhóm trưởng. Bản tách riêng cũng được sinh tại `reports/scenario_explanation_detailed.md`.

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


## Kiểm Tra Source Và File Safety

Bảng này ghi lại source có nằm trong allowlist không, transport có an toàn không, file tải xuống có pass safety scan không, và SHA-256 để truy vết lại sample.

| Dataset | Source status | Download safety | Ghi chú | SHA-256 |
|---|---|---|---|---|
| W3C CSVW Test Cases | Passed | Passed | allowlisted_host=w3c.github.io; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/csvw/test019.csv=6045e523b338c8934b7e9c918c3de59925f9ff90a26fb17a86c9388da41bbaad; data/csvw/test051.csv=9c3aab2498fdcb45a8bb226945d11273972790db72d11ef22f...` |
| csv-spectrum | Passed | Passed | allowlisted_host=github.com; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/csv_spectrum/comma_in_quotes.csv=f7654bf8e69586c8fe7f7f89392d2ed551be0e468e7101187bb482357d9a7815; data/csv_spectrum/newlines.csv=7d05c17ec14367b2cf0dc4777...` |
| GDELT Event Files | Warning | Passed | allowlisted_host=data.gdeltproject.org; transport=http; chỉ cho phép vì source official này chưa có HTTPS ổn định trong probe hiện tại; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/gdelt_events/gdelt_events_20260506_sample_1000.csv=18f8eb5e1375f306f95475fb8d56985e348ffbfcef70cb58da92f6a09625fec7; data/gdelt_events/20260506.export.CSV....` |
| JSONTestSuite | Passed | Passed | allowlisted_host=github.com; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/json_testsuite/i_structure_UTF-8_BOM_empty_object.json=aa25e978046d680ef8740d837e6de5bc1e2a2dc6089dbda1012544b538d53f65; data/json_testsuite/n_array_1_true...` |
| openFDA Drug Event API | Passed | Passed | allowlisted_host=api.fda.gov; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/openfda_drug_event/drug_event_limit_10.json=66880f746f993c50cb6aa40b668b959e9c4ac4aa3fa8f7ac5d732beba8b534a8` |
| SEC EDGAR data APIs | Passed | Passed | allowlisted_host=data.sec.gov; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/sec_edgar/CIK0000320193_submissions.json=3f737dc9c53367e65f6131057e597f8d389fac6127acf012c1b5b15331b0cfbe; data/sec_edgar/master_20260508.idx=289c8ed0b1552...` |
| GH Archive | Passed | Passed | allowlisted_host=data.gharchive.org; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/gharchive/gharchive_2026_05_01_00_sample_1000.jsonl=f91ce371e7c90f8a65a670b5bc6b39174372b4e77fa92bd330448bb2b37f069a` |
| Stack Exchange Data Dump | Passed | Passed | allowlisted_host=archive.org; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/stackexchange_xml/posts_sample.xml=5848a9e6ec7bd387c0fa3560771a2c2cb46445dea07e9da8f4416af467a9a070` |
| arXiv OAI-PMH | Passed | failed | allowlisted_host=export.arxiv.org; transport=https; HTTPSConnectionPool(host='export.arxiv.org', port=443): Max retries exceeded with url: /oai2?verb=ListRecords&metadataPrefix=oai_dc&from=2026-05-01&until=2026-05-01 (Caused by NameResolutionError("HTTPSConnection(host='export.arxiv.org', port=443): Failed to resolve 'export.arxiv.org' ([Errno 8] nodename nor servname provided, or not known)")) | `` |
| Wikimedia Pageviews | Passed | Passed | allowlisted_host=dumps.wikimedia.org; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/wikimedia_pageviews/pageviews_20260501_00_sample_1000.txt=8d47e37ef1407b29c7d65d37e5cbe67ae6ce5903f17842965e05fc37956768e4` |
| LogHub Apache | Passed | Passed | allowlisted_host=zenodo.org; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/loghub_apache/apache_sample_100.log=7a879a01dcf8421f61ecd0e149f708990322f4f75d4c4d365f2420a72839a27d` |
| NYC TLC Trip Record Data | Passed | Passed | file local đã tồn tại; danh tính source gốc cần được ghi nhận riêng; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/nyc_tlc/yellow_tripdata_2026_01_sample_1000.parquet=f41ede50ef7434a6646c89cfb21528a1debd906789fecb97afb143c1828a351d` |
| Open Targets Disease Parquet | Passed | Passed | allowlisted_host=ftp.ebi.ac.uk; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/open_targets/disease_sample_100.parquet=f59d771af58987d71624862207409ebed3d2ead3814ce5e3ba8defde07e563a8` |
| Apache Avro test resources | Passed | failed | allowlisted_host=github.com; transport=https; HTTPSConnectionPool(host='api.github.com', port=443): Max retries exceeded with url: /repos/apache/avro/contents/lang/java/avro/src/test/resources (Caused by NameResolutionError("HTTPSConnection(host='api.github.com', port=443): Failed to resolve 'api.github.com' ([Errno 8] nodename nor servname provided, or not known)")) | `` |
| Apache ORC examples | Passed | Passed | allowlisted_host=github.com; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/apache_orc/orc-file-11-format.orc=20248562f9a912be1438954f667badc50d666fc30f8d5a20b9c8849464ae434e; data/apache_orc/decimal.orc=5b9715d9674bcb83ab4939ddfd0...` |
| World Bank API Excel download | Passed | Passed | allowlisted_host=api.worldbank.org; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/worldbank/pop_india.xls=6f0e43eef04f8ae997e26853ce2da1d00a768fc337282882e969fc95a853dd21` |
| UCI Online Retail | Passed | Passed | allowlisted_host=archive.ics.uci.edu; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/uci_online_retail/online_retail_sample_1000.xlsx=e6ecfe3ee110ea4e665539b11da8ca0c1bdcf6041082f3d30a0c6979426a3e71` |
| NOAA GHCN Daily | Passed | Passed | allowlisted_host=www.ncei.noaa.gov; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/noaa_ghcn/VM000048900_sample_200_lines.dly=7bcf2995fec6247531aa7ab2cd37e8607a62fb8afcc04ec39d9516fca18141ac` |
| GDELT Event ZIP | Warning | Passed | allowlisted_host=data.gdeltproject.org; transport=http; chỉ cho phép vì source official này chưa có HTTPS ổn định trong probe hiện tại; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/gdelt_events/gdelt_events_20260506_sample_1000.csv=18f8eb5e1375f306f95475fb8d56985e348ffbfcef70cb58da92f6a09625fec7; data/gdelt_events/20260506.export.CSV....` |
| USGS Earthquake GeoJSON Feed | Passed | Passed | allowlisted_host=earthquake.usgs.gov; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/usgs_geojson/all_day.geojson=d8d9c17abf4881591d7a8fc42903500cf97dbbac9cd96d7aa4330a863b8086c8` |
| OSM Overpass Hoan Kiem | Passed | Passed | allowlisted_host=overpass-api.de; transport=https; sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng | `data/osm_overpass/hoankiem_osm_sample.json=5f34e92a19692dd6659fb4fc22a66da8b07013efcffa727d7e89afd2b84a933f` |

## Evidence Chi Tiết Theo Scenario

Mỗi dòng dưới đây là một claim coverage. Cột `Frequency in sample` cho biết hiện tượng/kịch bản xuất hiện bao nhiêu lần hoặc chiếm bao nhiêu phần trăm trong raw sample.

| Data type | Scenario group | Dataset | Status | Ý nghĩa | Ví dụ Violation cần bắt | Frequency in sample | Evidence |
|---|---|---|---|---|---|---|---|
| CSV | Dialect & layout | W3C CSVW Test Cases | Verified | CSV dialect/layout nghĩa là kiểm tra parser có xử lý đúng delimiter, header, comment/header-offset, TSV vs CSV, và row shape khác nhau hay không. | Dùng sai delimiter làm cả dòng TSV thành 1 cột, hoặc coi comment/header metadata là data row khiến row count/schema sai. | files=3; TSV files=1/3 (33.33%); headerless candidate files=1/3 (33.33%); files_with_row_shape_variation=1/3 (33.33%); parsed_rows=10 | test019.csv: delimiter=',', field_counts={5: 2}, first_line='1,ADDISON AV,Celtis australis,Large Tree Routine Prune,10/18/2010'; test051.csv: delimiter=',', field_counts={1: 2, 5: 3}, first_line='# publisher City of Palo Alto'; tree-ops.tsv: delimiter='\t', field_counts={5: 3}, first_line='GID\tOn Street\tSpecies\tTrim Cycle\tInventory Date' |
| CSV | Dialect & layout | csv-spectrum | Verified | CSV quoted edge cases nghĩa là kiểm tra dấu phẩy hoặc newline nằm bên trong dấu quote có làm lệch dòng/lệch cột hay không. | Parser split newline bên trong quote thành record mới, hoặc split dấu phẩy trong quote thành cột mới. | quoted_newline_files=2/3 (66.67%); files_with_row_shape_variation=0/3 (0.0%); parsed_rows=9 | comma_in_quotes.csv: rows=2, field_counts={5: 2}, quoted_newline=False; newlines.csv: rows=4, field_counts={3: 4}, quoted_newline=True; quotes_and_newlines.csv: rows=3, field_counts={2: 3}, quoted_newline=True |
| CSV | Semantics | GDELT Event Files | Verified | CSV semantics nghĩa là kiểm tra dữ liệu CSV sản xuất thực tế có ổn định số cột, có ký tự non-ASCII, timestamp/field nghiệp vụ và input nén lớn hay không. | Một số dòng lệch số cột, encoding lỗi làm mất ký tự quốc tế, hoặc timestamp/event field không parse được. | stable_field_count_rows=1000/1000 (100.0%); non_ascii_lines=23/1000 (2.3%); field_count_distribution={58: 1000} | 1000 rows; tab field count distribution {58: 1000}; non_ascii_bytes=106 |
| JSON / JSONL | Syntax | JSONTestSuite | Verified | JSON syntax nghĩa là phân biệt file JSON hợp lệ, file JSON cố ý sai cú pháp, BOM/unicode edge case mà không tự sửa dữ liệu. | Parser âm thầm chấp nhận JSON sai cú pháp, hoặc reject file JSON hợp lệ vì BOM/unicode edge case. | valid_json_parsed=2/5 (40.0%); invalid_json_rejected=2/5 (40.0%); implementation_defined_cases=1/5 (20.0%) | i_structure_UTF-8_BOM_empty_object.json: parsed=True; n_array_1_true_without_comma.json: parsed=False; n_object_trailing_comma.json: parsed=False; y_array_arraysWithSpaces.json: parsed=True; y_object_empty.json: parsed=True |
| JSON / JSONL | Structure | openFDA Drug Event API | Verified | Nested JSON structure nghĩa là kiểm tra object/array lồng nhau, key tùy chọn, số lượng phần tử trong mảng thay đổi theo record. | Pipeline giả định mỗi record chỉ có một drug/reaction hoặc coi optional missing key là lỗi fatal. | records_with_multiple_drugs=6/10 (60.0%); records_with_multiple_reactions=5/10 (50.0%); patient_keysets=4 over 10 records | 10 records; patient_keysets=4; drug_counts=[1, 1, 1, 1, 9, 6, 2, 3, 2, 2]; reaction_counts=[2, 4, 2, 1, 1, 1, 2, 1, 2, 1] |
| JSON / JSONL | Transport | SEC EDGAR data APIs | Verified | API JSON/IDX transport nghĩa là kiểm tra JSON API nhiều array có cùng độ dài, index text pipe-delimited có đủ field, và date/index parse ổn định. | Một array dài/ngắn khác các array còn lại, hoặc dòng IDX thiếu field khiến accession/date mapping sai. | aligned_recent_arrays=16/16 (100.0%); malformed_idx_rows=0/6441 (0.0%) | recent arrays length values=[1000]; IDX rows=6441, bad_pipe_rows=0 |
| JSON / JSONL | Structure | GH Archive | Verified | JSONL event drift nghĩa là kiểm tra stream event có nhiều event type, payload schema thay đổi theo type và không duplicate event id trong sample. | Validator áp một schema payload duy nhất cho mọi event type, làm PushEvent pass nhưng PullRequestEvent/IssuesEvent fail sai. | event_type_distribution=PushEvent=851/1000 (85.1%), CreateEvent=52/1000 (5.2%), PullRequestEvent=22/1000 (2.2%), DeleteEvent=20/1000 (2.0%), IssuesEvent=16/1000 (1.6%), WatchEvent=11/1000 (1.1%), PullRequestReviewCommentEvent=8/1000 (0.8%), PullRequestReviewEvent=7/1000 (0.7%), other_keys=3; payload_keysets=13 over 1000 events; duplicate_ids=0/1000 (0.0%) | 1000 events; types={'PushEvent': 851, 'CreateEvent': 52, 'PullRequestEvent': 22, 'DeleteEvent': 20, 'IssuesEvent': 16, 'WatchEvent': 11, 'PullRequestReviewCommentEvent': 8, 'PullRequestReviewEvent': 7}; payload_keysets=13; duplicate_ids=0 |
| XML | Content | Stack Exchange Data Dump | Verified | XML content nghĩa là kiểm tra XML dạng row attributes, text HTML đã escape, attribute nullable/missing trong raw dump. | Parser coi escaped HTML trong Body là XML node thật, hoặc bắt mọi row phải có OwnerUserId. | html_like_body_rows=80/80 (100.0%); missing_owner_rows=7/80 (8.75%); unique_attribute_names=22 | 80 XML row elements; unique_attrs=22; html_like_body_rows=80; missing_owner_rows=7 |
| XML | Validation | arXiv OAI-PMH | Failed | XML validation/namespace nghĩa là kiểm tra XML envelope có namespace/prefix/schema-like structure, record hoặc error envelope hợp lệ. | Code tìm tag record không kèm namespace nên báo 0 records dù XML hợp lệ. |  | HTTPSConnectionPool(host='export.arxiv.org', port=443): Max retries exceeded with url: /oai2?verb=ListRecords&metadataPrefix=oai_dc&from=2026-05-01&until=2026-05-01 (Caused by NameResolutionError("HTTPSConnection(host='export.arxiv.org', port=443): Failed to resolve 'export.arxiv.org' ([Errno 8] nodename nor servname provided, or not known)")) |
| TXT / log | Streaming | Wikimedia Pageviews | Verified | Text gzip log streaming nghĩa là kiểm tra file text nén theo batch có số field ổn định và xử lý Unicode title. | Decode sai encoding làm mất ký tự Unicode, hoặc split text không đúng khiến count/bytes bị lệch cột. | stable_4_field_rows=1000/1000 (100.0%); non_ascii_lines=4/1000 (0.4%); field_count_distribution={4: 1000} | 1000 rows; field_counts={4: 1000}; non_ascii_lines=4 |
| TXT / log | Layout | LogHub Apache | Verified | Log layout nghĩa là kiểm tra dòng log parse được timestamp/level/message, có nhiều template/log level và free-text tail. | Regex quá cứng làm fail khi message tail thay đổi, hoặc bỏ mất log level nên không phân loại severity được. | parse_success=100/100 (100.0%); parse_failures=0/100 (0.0%); level_distribution=error=70/100 (70.0%), notice=30/100 (30.0%) | 100 rows; parse_failures=0; levels={'notice': 30, 'error': 70} |
| Parquet | Schema | NYC TLC Trip Record Data | Verified | Parquet schema/range nghĩa là kiểm tra schema typed columnar và các tín hiệu DQ như giá trị âm, zero distance, zero passenger. | Reader ép mọi cột thành string hoặc bỏ qua outlier nên không phát hiện negative fare/zero distance. | zero_distance=7/1000 (0.7%); negative_fare=7/1000 (0.7%); zero_passenger=12/1000 (1.2%) | 1000 rows, 20 columns; zero_distance=7; negative_fare=7; zero_passenger=12 |
| Parquet | Layout | Open Targets Disease Parquet | Verified | Parquet layout/nested nghĩa là kiểm tra đọc selective từ dataset Parquet public và phát hiện cột list/struct/map. | Pipeline flatten/drop nested fields mà không ghi nhận, làm mất parents/children/synonyms. | nested_columns=10/14 (71.43%); sampled_rows=100 | 100 rows; 14 columns; nested_columns=['dbXRefs', 'parents', 'synonyms', 'obsoleteTerms', 'obsoleteXRefs', 'children', 'ancestors', 'therapeuticAreas'] |
| Avro | Compatibility | Apache Avro test resources | Failed | Avro compatibility nghĩa là kiểm tra object container file có writer schema, union/logical/nested field để phục vụ schema evolution. | Chỉ có .avsc schema file nhưng không có record data, hoặc reader schema thiếu default khi field mới xuất hiện. |  | HTTPSConnectionPool(host='api.github.com', port=443): Max retries exceeded with url: /repos/apache/avro/contents/lang/java/avro/src/test/resources (Caused by NameResolutionError("HTTPSConnection(host='api.github.com', port=443): Failed to resolve 'api.github.com' ([Errno 8] nodename nor servname provided, or not known)")) |
| ORC | Compatibility | Apache ORC examples | Verified | ORC compatibility nghĩa là kiểm tra schema ORC, decimal/timestamp/nested fields và khả năng reader đọc file columnar binary. | Reader không hỗ trợ file ORC đang dùng, hoặc đọc sai decimal/timestamp vì compatibility/timezone issue. | rows=7500; top_level_columns=14; nested_type_mentions=14; decimal_type_mentions=2; timestamp_type_mentions=1 | rows=7500; columns=14; nested_type_mentions=14; decimal_type_mentions=2; timestamp_type_mentions=1 |
| XLSX | Workbook structure | World Bank API Excel download | Verified | Excel workbook structure nghĩa là kiểm tra workbook nhiều sheet, header offset, blank cells, và mixed cell types trong preview. | Đọc nhầm dòng metadata làm header chính, hoặc bỏ qua sheet metadata nên schema/report sai. | sheets=3; blank_cells=264/350 (75.43%); mixed_type_columns=4/70 (5.71%) | sheets=['Data', 'Metadata - Countries', 'Metadata - Indicators']; preview_shape=(5, 70); blank_cells=264; mixed_type_columns=4 |
| XLSX | Cell semantics | UCI Online Retail | Verified | Excel cell semantics nghĩa là kiểm tra workbook transactional có mixed types/date/cell blanks/duplicate-like business rows. | Date bị giữ thành string không validate được, hoặc blank CustomerID/duplicate invoice bị bỏ qua. | sheets=1; blank_cells=0/160 (0.0%); mixed_type_columns=6/8 (75.0%) | sheets=['Sheet1']; preview_shape=(20, 8); blank_cells=0; mixed_type_columns=6 |
| Fixed-width | Layout | NOAA GHCN Daily | Verified | Fixed-width layout nghĩa là kiểm tra dòng có độ dài cố định, offset element code, sentinel missing value và domain flags. | Dùng split whitespace làm mất vị trí offset, hoặc coi -9999 là giá trị đo thật. | stable_line_length_rows=200/200 (100.0%); missing_marker_lines=197/200 (98.5%); element_distribution=TMAX=52/200 (26.0%), TMIN=52/200 (26.0%), TAVG=52/200 (26.0%), PRCP=44/200 (22.0%) | 200 rows; line_lengths={269: 200}; elements={'TMAX': 52, 'TMIN': 52, 'TAVG': 52, 'PRCP': 44}; missing_marker_lines=197 |
| Compressed archives | Integrity | GDELT Event ZIP | Verified | Compressed archive integrity nghĩa là kiểm tra archive có member hợp lệ, không path traversal, không executable/script payload. | Archive chứa member kiểu ../evil hoặc .sh/.exe nhưng extractor vẫn giải nén không kiểm tra. | archive_members=1; executable_like_members=0/1 (0.0%); path_traversal_like_members=0/1 (0.0%) | members=['20260506.export.CSV']; executable_like=[]; path_traversal_like=[] |
| Geospatial structured | GeoJSON family | USGS Earthquake GeoJSON Feed | Verified | GeoJSON nghĩa là kiểm tra FeatureCollection, geometry type, properties keyset, missing geometry và bbox/detail fields nếu có. | Feature thiếu geometry, geometry type ngoài whitelist, hoặc tọa độ nằm ngoài range lat/lon. | geometry_type_distribution=Point=557/557 (100.0%); missing_geometry=0/557 (0.0%); property_keysets=1 over 557 features | type=FeatureCollection; features=557; geometry_types={'Point': 557}; property_keysets=1; missing_geometry=0 |
| Geospatial structured | OSM family | OSM Overpass Hoan Kiem | Verified | OSM structured geospatial nghĩa là kiểm tra node/way/relation, sparse tags, missing tags và lat/lon cho node. | Pipeline giả định mọi element đều là node có lat/lon hoặc mọi element đều có tags. | element_type_distribution=node=35104/40161 (87.41%), way=4963/40161 (12.36%), relation=94/40161 (0.23%); tagged_elements=1923/40161 (4.79%); missing_tags=38238/40161 (95.21%); node_missing_lat_lon=0/35104 (0.0%) | elements=40161; types={'node': 35104, 'way': 4963, 'relation': 94}; tagged=1923; missing_tags=38238; node_missing_lat_lon=0 |

## Coverage Gaps

Các gap dưới đây là những kịch bản chưa có evidence thật từ raw public samples. Chúng được ghi là gap thay vì tạo dữ liệu giả để ép coverage.

| Data type | Gap | Lý do |
|---|---|---|
| CSV | Corrupt/partial CSV download | Chưa covered nếu không có official corrupt file; vòng này không mutate data để tự tạo lỗi. |
| JSON / JSONL | Transport truncation / partial final line | Chưa covered nếu raw source không có hiện tượng này; JSONTestSuite chỉ cover syntax invalidity. |
| XML | Malformed XML from truncation | Chưa covered; StackExchange/arXiv được xử lý như raw official XML, không tự cắt hỏng. |
| XLSX | Formulas / merged cells / hidden sheets | Chưa covered nếu World Bank/UCI raw workbook không có những đặc điểm này trong sample. |
| Compressed archives | Intentionally corrupt archive | Chưa covered; official archives được kỳ vọng pass integrity check, không tự corrupt file. |
| Fixed-width | Mainframe trailer/control totals | Chưa covered trong NOAA sample hiện tại. |

## Khuyến Nghị Giữ Dataset

| Dataset | Status | Local sample | Recommendation |
|---|---|---|---|
| W3C CSVW Test Cases | Verified | `data/csvw/test019.csv` | Keep - có measured evidence |
| csv-spectrum | Verified | `data/csv_spectrum/comma_in_quotes.csv` | Keep - có measured evidence |
| GDELT Event Files | Verified | `data/gdelt_events/gdelt_events_20260506_sample_1000.csv` | Keep - có measured evidence |
| JSONTestSuite | Verified | `data/json_testsuite/i_structure_UTF-8_BOM_empty_object.json` | Keep - có measured evidence |
| openFDA Drug Event API | Verified | `data/openfda_drug_event/drug_event_limit_10.json` | Keep - có measured evidence |
| SEC EDGAR data APIs | Verified | `data/sec_edgar/CIK0000320193_submissions.json` | Keep - có measured evidence |
| GH Archive | Verified | `data/gharchive/gharchive_2026_05_01_00_sample_1000.jsonl` | Keep - có measured evidence |
| Stack Exchange Data Dump | Verified | `data/stackexchange_xml/posts_sample.xml` | Keep - có measured evidence |
| arXiv OAI-PMH | Failed | `data/arxiv_oai/arxiv_oai_2026_05_01.xml` | Fix source hoặc skip |
| Wikimedia Pageviews | Verified | `data/wikimedia_pageviews/pageviews_20260501_00_sample_1000.txt` | Keep - có measured evidence |
| LogHub Apache | Verified | `data/loghub_apache/apache_sample_100.log` | Keep - có measured evidence |
| NYC TLC Trip Record Data | Verified | `data/nyc_tlc/yellow_tripdata_2026_01_sample_1000.parquet` | Keep - có measured evidence |
| Open Targets Disease Parquet | Verified | `data/open_targets/disease_sample_100.parquet` | Keep - có measured evidence |
| Apache Avro test resources | Failed | `data/apache_avro/weather.avro` | Fix source hoặc skip |
| Apache ORC examples | Verified | `data/apache_orc/orc-file-11-format.orc` | Keep - có measured evidence |
| World Bank API Excel download | Verified | `data/worldbank/pop_india.xls` | Keep - có measured evidence |
| UCI Online Retail | Verified | `data/uci_online_retail/online_retail_sample_1000.xlsx` | Keep - có measured evidence |
| NOAA GHCN Daily | Verified | `data/noaa_ghcn/VM000048900_sample_200_lines.dly` | Keep - có measured evidence |
| GDELT Event ZIP | Verified | `data/gdelt_events/gdelt_events_20260506_sample_1000.csv` | Keep - có measured evidence |
| USGS Earthquake GeoJSON Feed | Verified | `data/usgs_geojson/all_day.geojson` | Keep - có measured evidence |
| OSM Overpass Hoan Kiem | Verified | `data/osm_overpass/hoankiem_osm_sample.json` | Keep - có measured evidence |
