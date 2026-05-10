#!/usr/bin/env python3
import bz2
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import shutil
import statistics
import tarfile
import zipfile
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from textwrap import dedent
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, urljoin, urlparse
import xml.etree.ElementTree as ET

import duckdb
import fastavro
import pandas as pd
import py7zr
import pyarrow.parquet as pq
import requests
from tqdm import tqdm

try:
    import pyarrow.orc as arrow_orc
except Exception:  # pragma: no cover - depends on local Arrow build
    arrow_orc = None


PROBE_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PROBE_ROOT.parent
DATA_DIR = PROBE_ROOT / "data"
REPORTS_DIR = PROBE_ROOT / "reports"
SEC_USER_AGENT = "dq-raw-probe ssseul@example.com"
DEFAULT_HEADERS = {"User-Agent": "dq-raw-probe/1.0"}
MAX_LOCAL_SAMPLE_BYTES = 50 * 1024 * 1024
MAX_ARCHIVE_MEMBER_BYTES = 100 * 1024 * 1024
TRUSTED_SOURCE_HOSTS = {
    "api.fda.gov",
    "api.github.com",
    "api.worldbank.org",
    "archive.ics.uci.edu",
    "archive.org",
    "data.gharchive.org",
    "data.gdeltproject.org",
    "data.sec.gov",
    "dumps.wikimedia.org",
    "earthquake.usgs.gov",
    "export.arxiv.org",
    "ftp.ebi.ac.uk",
    "github.com",
    "oaipmh.arxiv.org",
    "overpass-api.de",
    "raw.githubusercontent.com",
    "w3c.github.io",
    "www.ncei.noaa.gov",
    "www.sec.gov",
    "zenodo.org",
}
HTTP_ALLOWED_HOSTS = {
    # GDELT historically serves these files over HTTP. Keep it explicit and
    # visible in reports because transport integrity is weaker than HTTPS.
    "data.gdeltproject.org",
}
DANGEROUS_SUFFIXES = {
    ".app",
    ".bat",
    ".cmd",
    ".command",
    ".dmg",
    ".dll",
    ".dylib",
    ".exe",
    ".js",
    ".pkg",
    ".ps1",
    ".scr",
    ".sh",
    ".so",
    ".vbs",
}
EXECUTABLE_MAGICS = (
    b"MZ",
    b"\x7fELF",
    b"\xca\xfe\xba\xbe",
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
)


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    data_type: str
    scenario_group: str
    scenarios: Tuple[str, ...]
    source_name: str
    source_url: str
    sample_path: str
    downloader: str
    verifier: str
    credibility: str
    expected_evidence: str


SCENARIO_MEANINGS: Dict[str, str] = {
    "csvw_dialect": "CSV dialect/layout nghĩa là kiểm tra parser có xử lý đúng delimiter, header, comment/header-offset, TSV vs CSV, và row shape khác nhau hay không.",
    "csv_spectrum_edges": "CSV quoted edge cases nghĩa là kiểm tra dấu phẩy hoặc newline nằm bên trong dấu quote có làm lệch dòng/lệch cột hay không.",
    "gdelt_events": "CSV semantics nghĩa là kiểm tra dữ liệu CSV sản xuất thực tế có ổn định số cột, có ký tự non-ASCII, timestamp/field nghiệp vụ và input nén lớn hay không.",
    "json_testsuite": "JSON syntax nghĩa là phân biệt file JSON hợp lệ, file JSON cố ý sai cú pháp, BOM/unicode edge case mà không tự sửa dữ liệu.",
    "openfda_drug_event": "Nested JSON structure nghĩa là kiểm tra object/array lồng nhau, key tùy chọn, số lượng phần tử trong mảng thay đổi theo record.",
    "sec_edgar": "API JSON/IDX transport nghĩa là kiểm tra JSON API nhiều array có cùng độ dài, index text pipe-delimited có đủ field, và date/index parse ổn định.",
    "gharchive": "JSONL event drift nghĩa là kiểm tra stream event có nhiều event type, payload schema thay đổi theo type và không duplicate event id trong sample.",
    "stackexchange_xml": "XML content nghĩa là kiểm tra XML dạng row attributes, text HTML đã escape, attribute nullable/missing trong raw dump.",
    "arxiv_oai_xml": "XML validation/namespace nghĩa là kiểm tra XML envelope có namespace/prefix/schema-like structure, record hoặc error envelope hợp lệ.",
    "wikimedia_pageviews": "Text gzip log streaming nghĩa là kiểm tra file text nén theo batch có số field ổn định và xử lý Unicode title.",
    "loghub_apache": "Log layout nghĩa là kiểm tra dòng log parse được timestamp/level/message, có nhiều template/log level và free-text tail.",
    "nyc_tlc_yellow_tripdata": "Parquet schema/range nghĩa là kiểm tra schema typed columnar và các tín hiệu DQ như giá trị âm, zero distance, zero passenger.",
    "open_targets_disease": "Parquet layout/nested nghĩa là kiểm tra đọc selective từ dataset Parquet public và phát hiện cột list/struct/map.",
    "apache_avro_examples": "Avro compatibility nghĩa là kiểm tra object container file có writer schema, union/logical/nested field để phục vụ schema evolution.",
    "apache_orc_examples": "ORC compatibility nghĩa là kiểm tra schema ORC, decimal/timestamp/nested fields và khả năng reader đọc file columnar binary.",
    "worldbank_wdi_excel": "Excel workbook structure nghĩa là kiểm tra workbook nhiều sheet, header offset, blank cells, và mixed cell types trong preview.",
    "uci_online_retail": "Excel cell semantics nghĩa là kiểm tra workbook transactional có mixed types/date/cell blanks/duplicate-like business rows.",
    "noaa_ghcn_daily": "Fixed-width layout nghĩa là kiểm tra dòng có độ dài cố định, offset element code, sentinel missing value và domain flags.",
    "gdelt_archive_integrity": "Compressed archive integrity nghĩa là kiểm tra archive có member hợp lệ, không path traversal, không executable/script payload.",
    "usgs_geojson": "GeoJSON nghĩa là kiểm tra FeatureCollection, geometry type, properties keyset, missing geometry và bbox/detail fields nếu có.",
    "osm_overpass_hoankiem": "OSM structured geospatial nghĩa là kiểm tra node/way/relation, sparse tags, missing tags và lat/lon cho node.",
}


SCENARIO_EXAMPLES: Dict[str, Dict[str, str]] = {
    "csvw_dialect": {
        "good": "Parser đọc đúng CSV/TSV theo delimiter thật, nhận diện comment/header rule, các dòng data ra đúng số cột kỳ vọng.",
        "violation": "Dùng sai delimiter làm cả dòng TSV thành 1 cột, hoặc coi comment/header metadata là data row khiến row count/schema sai.",
    },
    "csv_spectrum_edges": {
        "good": "Field có dấu phẩy hoặc newline trong quote vẫn được giữ là một field, không làm tăng số dòng/cột sai.",
        "violation": "Parser split newline bên trong quote thành record mới, hoặc split dấu phẩy trong quote thành cột mới.",
    },
    "gdelt_events": {
        "good": "1,000 dòng GDELT đều giữ field count ổn định, vẫn đọc được ký tự non-ASCII và các field thời gian/sự kiện.",
        "violation": "Một số dòng lệch số cột, encoding lỗi làm mất ký tự quốc tế, hoặc timestamp/event field không parse được.",
    },
    "json_testsuite": {
        "good": "JSON hợp lệ parse thành công; JSON cố ý sai như trailing comma hoặc thiếu dấu phẩy bị reject rõ ràng.",
        "violation": "Parser âm thầm chấp nhận JSON sai cú pháp, hoặc reject file JSON hợp lệ vì BOM/unicode edge case.",
    },
    "openfda_drug_event": {
        "good": "Record có patient object, drug[]/reaction[] lồng nhau, số phần tử array và optional keys thay đổi nhưng vẫn infer/validate được.",
        "violation": "Pipeline giả định mỗi record chỉ có một drug/reaction hoặc coi optional missing key là lỗi fatal.",
    },
    "sec_edgar": {
        "good": "Các array trong filings.recent có cùng độ dài và daily index IDX tách được đúng 5 field pipe-delimited.",
        "violation": "Một array dài/ngắn khác các array còn lại, hoặc dòng IDX thiếu field khiến accession/date mapping sai.",
    },
    "gharchive": {
        "good": "JSONL đọc từng event độc lập; nhiều event type có payload keyset khác nhau nhưng vẫn được thống kê đúng.",
        "violation": "Validator áp một schema payload duy nhất cho mọi event type, làm PushEvent pass nhưng PullRequestEvent/IssuesEvent fail sai.",
    },
    "stackexchange_xml": {
        "good": "XML row attributes parse được, Body chứa escaped HTML, attribute như OwnerUserId có thể missing nhưng record vẫn hợp lệ.",
        "violation": "Parser coi escaped HTML trong Body là XML node thật, hoặc bắt mọi row phải có OwnerUserId.",
    },
    "arxiv_oai_xml": {
        "good": "Parser xử lý namespace/prefix của OAI-PMH và đọc được record hoặc error envelope hợp lệ.",
        "violation": "Code tìm tag record không kèm namespace nên báo 0 records dù XML hợp lệ.",
    },
    "wikimedia_pageviews": {
        "good": "Mỗi dòng pageviews có 4 field chính; title Unicode không làm vỡ encoding hoặc field count.",
        "violation": "Decode sai encoding làm mất ký tự Unicode, hoặc split text không đúng khiến count/bytes bị lệch cột.",
    },
    "loghub_apache": {
        "good": "Mỗi dòng log parse được timestamp/level/message; nhiều log level và message template được giữ lại để phân tích.",
        "violation": "Regex quá cứng làm fail khi message tail thay đổi, hoặc bỏ mất log level nên không phân loại severity được.",
    },
    "nyc_tlc_yellow_tripdata": {
        "good": "Parquet đọc đúng schema typed columns và flag được tín hiệu DQ như fare âm, trip_distance bằng 0, passenger_count bằng 0.",
        "violation": "Reader ép mọi cột thành string hoặc bỏ qua outlier nên không phát hiện negative fare/zero distance.",
    },
    "open_targets_disease": {
        "good": "Parquet nested columns như list/struct đọc được, sample selective vẫn giữ schema nested.",
        "violation": "Pipeline flatten/drop nested fields mà không ghi nhận, làm mất parents/children/synonyms.",
    },
    "apache_avro_examples": {
        "good": "Avro object container có writer schema, records, union/logical/nested fields để test schema evolution.",
        "violation": "Chỉ có .avsc schema file nhưng không có record data, hoặc reader schema thiếu default khi field mới xuất hiện.",
    },
    "apache_orc_examples": {
        "good": "ORC reader đọc được schema có decimal/timestamp/nested type và row count hợp lệ.",
        "violation": "Reader không hỗ trợ file ORC đang dùng, hoặc đọc sai decimal/timestamp vì compatibility/timezone issue.",
    },
    "worldbank_wdi_excel": {
        "good": "Workbook nhiều sheet, có header offset/blank cells/mixed cell types nhưng vẫn preview và profile được.",
        "violation": "Đọc nhầm dòng metadata làm header chính, hoặc bỏ qua sheet metadata nên schema/report sai.",
    },
    "uci_online_retail": {
        "good": "Excel transactional data parse được InvoiceDate, numeric fields, mixed business rows và blank/duplicate-like records.",
        "violation": "Date bị giữ thành string không validate được, hoặc blank CustomerID/duplicate invoice bị bỏ qua.",
    },
    "noaa_ghcn_daily": {
        "good": "Fixed-width line giữ đúng độ dài và offsets; sentinel -9999 được nhận diện là missing marker.",
        "violation": "Dùng split whitespace làm mất vị trí offset, hoặc coi -9999 là giá trị đo thật.",
    },
    "gdelt_archive_integrity": {
        "good": "Archive mở được, member list hợp lệ, không có path traversal hoặc executable/script payload.",
        "violation": "Archive chứa member kiểu ../evil hoặc .sh/.exe nhưng extractor vẫn giải nén không kiểm tra.",
    },
    "usgs_geojson": {
        "good": "GeoJSON là FeatureCollection, mỗi feature có geometry/properties và tọa độ hợp lệ.",
        "violation": "Feature thiếu geometry, geometry type ngoài whitelist, hoặc tọa độ nằm ngoài range lat/lon.",
    },
    "osm_overpass_hoankiem": {
        "good": "OSM sample có node/way/relation, tags thưa, node có lat/lon; validator không bắt mọi element phải giống nhau.",
        "violation": "Pipeline giả định mọi element đều là node có lat/lon hoặc mọi element đều có tags.",
    },
}


SCENARIO_DETAIL_BLOCKS: Dict[str, str] = {
    "csvw_dialect": dedent(
        """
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

        Một lỗi khác là BOM ở đầu file làm tên cột đầu tiên bị biến thành `ï»¿id` hoặc `\ufeffid`:

        ```text
        \ufeffid,name,age
        1,Khoa,21
        ```

        **DQ checks nên chạy**

        - Detect delimiter candidate và field-count distribution.
        - Kiểm tra header có tồn tại không, header có bị BOM không.
        - Kiểm tra số cột mỗi dòng có ổn định không.
        - Ghi lại dialect metadata để replay ingestion đúng format.
        """
    ).strip(),
    "csv_spectrum_edges": dedent(
        """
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
        """
    ).strip(),
    "gdelt_events": dedent(
        """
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
        """
    ).strip(),
    "json_testsuite": dedent(
        """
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
        """
    ).strip(),
    "openfda_drug_event": dedent(
        """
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
        """
    ).strip(),
    "sec_edgar": dedent(
        """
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
        """
    ).strip(),
    "gharchive": dedent(
        """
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
        """
    ).strip(),
    "stackexchange_xml": dedent(
        """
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
        """
    ).strip(),
    "arxiv_oai_xml": dedent(
        """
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
        """
    ).strip(),
    "wikimedia_pageviews": dedent(
        """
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
        """
    ).strip(),
    "loghub_apache": dedent(
        """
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
        """
    ).strip(),
    "nyc_tlc_yellow_tripdata": dedent(
        """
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
        """
    ).strip(),
    "open_targets_disease": dedent(
        """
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
        """
    ).strip(),
    "apache_avro_examples": dedent(
        """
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
        """
    ).strip(),
    "apache_orc_examples": dedent(
        """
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
        """
    ).strip(),
    "worldbank_wdi_excel": dedent(
        """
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
        """
    ).strip(),
    "uci_online_retail": dedent(
        """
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
        """
    ).strip(),
    "noaa_ghcn_daily": dedent(
        """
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
        """
    ).strip(),
    "gdelt_archive_integrity": dedent(
        """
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
        """
    ).strip(),
    "usgs_geojson": dedent(
        """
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
        """
    ).strip(),
    "osm_overpass_hoankiem": dedent(
        """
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
        """
    ).strip(),
}


class SimpleHTMLLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag != "a":
            return
        for key, value in attrs:
            if key == "href" and value:
                self.links.append(value)


def log(message: str) -> None:
    print(f"[taxonomy-probe] {message}", flush=True)


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update(DEFAULT_HEADERS)
    return s


def combine_status(statuses: Iterable[str]) -> str:
    values = set(statuses)
    if "Failed" in values:
        return "Failed"
    if "Warning" in values:
        return "Warning"
    return "Passed"


def source_trust_result(url: str) -> Dict[str, str]:
    if url.startswith("local "):
        return {
            "status": "Passed",
            "notes": "local existing file; source identity must be documented externally",
        }

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    notes: List[str] = []
    status = "Passed"

    if parsed.username or parsed.password:
        return {"status": "Failed", "notes": "URL contains embedded credentials"}
    if parsed.scheme not in {"https", "http"}:
        return {"status": "Failed", "notes": f"unsupported URL scheme: {parsed.scheme or '<empty>'}"}
    if host not in TRUSTED_SOURCE_HOSTS:
        return {"status": "Failed", "notes": f"host is not allowlisted: {host or '<empty>'}"}

    notes.append(f"allowlisted_host={host}")
    if parsed.scheme == "https":
        notes.append("transport=https")
    elif host in HTTP_ALLOWED_HOSTS:
        status = "Warning"
        notes.append("transport=http; allowed only because this official source lacks a stable HTTPS path in this probe")
    else:
        return {"status": "Failed", "notes": f"plain HTTP is not allowed for host={host}"}

    return {"status": status, "notes": "; ".join(notes)}


def assert_trusted_download_url(url: str) -> Dict[str, str]:
    result = source_trust_result(url)
    if result["status"] == "Failed":
        raise RuntimeError(f"source trust check failed for {url}: {result['notes']}")
    return result


def assert_trusted_response_origin(response: requests.Response) -> None:
    result = source_trust_result(response.url)
    if result["status"] == "Failed":
        raise RuntimeError(f"redirect target trust check failed for {response.url}: {result['notes']}")


def trusted_get(s: requests.Session, url: str, **kwargs: Any) -> requests.Response:
    assert_trusted_download_url(url)
    current_url = url
    for _ in range(8):
        response = s.get(current_url, allow_redirects=False, **kwargs)
        if response.is_redirect or response.is_permanent_redirect:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise RuntimeError(f"redirect without Location header from {current_url}")
            current_url = urljoin(current_url, location)
            assert_trusted_download_url(current_url)
            continue
        assert_trusted_response_origin(response)
        return response
    raise RuntimeError(f"too many redirects while fetching {url}")


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def rel(path: Path) -> str:
    return str(path.relative_to(PROBE_ROOT))


def size_bytes(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def unsafe_archive_member(name: str) -> Optional[str]:
    if name.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", name):
        return "absolute path"
    parts = Path(name).parts
    if ".." in parts:
        return "path traversal"
    lowered_parts = [part.lower() for part in parts]
    if any(part.endswith(".app") for part in lowered_parts):
        return "application bundle member"
    if Path(name).suffix.lower() in DANGEROUS_SUFFIXES:
        return "dangerous executable/script suffix"
    return None


def executable_magic(path: Path) -> Optional[str]:
    raw = path.read_bytes()[:8]
    if raw.startswith(b"#!"):
        return "script shebang"
    for magic in EXECUTABLE_MAGICS:
        if raw.startswith(magic):
            return f"executable magic {magic!r}"
    return None


def archive_security_findings(path: Path) -> List[str]:
    findings: List[str] = []
    lower_name = path.name.lower()
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as zf:
                corrupt = zf.testzip()
                if corrupt:
                    findings.append(f"zip corrupt member: {corrupt}")
                for member in zf.infolist():
                    issue = unsafe_archive_member(member.filename)
                    if issue:
                        findings.append(f"{member.filename}: {issue}")
                    if member.file_size > MAX_ARCHIVE_MEMBER_BYTES:
                        findings.append(f"{member.filename}: member too large ({member.file_size} bytes)")
        elif lower_name.endswith(".tar.gz") or tarfile.is_tarfile(path):
            with tarfile.open(path) as tf:
                for member in tf.getmembers():
                    issue = unsafe_archive_member(member.name)
                    if issue:
                        findings.append(f"{member.name}: {issue}")
                    if member.size > MAX_ARCHIVE_MEMBER_BYTES:
                        findings.append(f"{member.name}: member too large ({member.size} bytes)")
        elif lower_name.endswith(".7z"):
            with py7zr.SevenZipFile(path) as archive:
                for member in archive.list():
                    issue = unsafe_archive_member(member.filename)
                    if issue:
                        findings.append(f"{member.filename}: {issue}")
                    if member.uncompressed > MAX_ARCHIVE_MEMBER_BYTES:
                        findings.append(f"{member.filename}: member too large ({member.uncompressed} bytes)")
    except Exception as exc:
        findings.append(f"archive inspection failed: {exc}")
    return findings


def output_paths(info: Dict[str, Any]) -> List[Path]:
    paths: List[Path] = []
    for key in ("sample_path", "archive_path", "index_path"):
        value = info.get(key)
        if isinstance(value, str) and not value.startswith(("http://", "https://")):
            paths.append(PROBE_ROOT / value)
    for value in info.get("all_files", []) or []:
        if isinstance(value, str) and not value.startswith(("http://", "https://")):
            paths.append(PROBE_ROOT / value)
    seen: set = set()
    unique: List[Path] = []
    for path in paths:
        if path not in seen:
            unique.append(path)
            seen.add(path)
    return unique


def post_download_safety_check(info: Dict[str, Any]) -> Dict[str, str]:
    paths = output_paths(info)
    notes: List[str] = []
    statuses: List[str] = []
    hashes: List[str] = []

    if not paths:
        return {"status": "Failed", "notes": "no local output path was produced", "sha256": ""}

    for path in paths:
        if not path.exists() or path.stat().st_size == 0:
            statuses.append("Failed")
            notes.append(f"{rel(path)} missing or empty")
            continue

        file_size = path.stat().st_size
        hashes.append(f"{rel(path)}={sha256_file(path)}")
        if file_size > MAX_LOCAL_SAMPLE_BYTES:
            statuses.append("Warning")
            notes.append(f"{rel(path)} exceeds local sample target ({file_size} bytes)")

        suffix = path.suffix.lower()
        if suffix in DANGEROUS_SUFFIXES:
            statuses.append("Failed")
            notes.append(f"{rel(path)} has dangerous suffix {suffix}")

        magic = executable_magic(path)
        if magic:
            statuses.append("Failed")
            notes.append(f"{rel(path)} looks executable: {magic}")

        archive_findings = archive_security_findings(path)
        if archive_findings:
            statuses.append("Failed")
            notes.extend(f"{rel(path)}: {finding}" for finding in archive_findings[:10])

    if not statuses:
        statuses.append("Passed")
    if not notes:
        notes.append("non-empty structured sample; no executable magic, dangerous suffix, archive traversal, or corrupt archive member detected")
    return {"status": combine_status(statuses), "notes": "; ".join(notes), "sha256": "; ".join(hashes)}


def download_file(
    s: requests.Session,
    url: str,
    dest: Path,
    headers: Optional[Dict[str, str]] = None,
    max_bytes: Optional[int] = None,
    timeout: int = 180,
) -> Path:
    assert_trusted_download_url(url)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    with trusted_get(s, url, headers=headers, stream=True, timeout=timeout) as response:
        response.raise_for_status()
        assert_trusted_response_origin(response)
        total = int(response.headers.get("content-length") or 0)
        if max_bytes is not None and total and total > max_bytes:
            raise RuntimeError(f"remote file too large for sample download: {total} bytes > {max_bytes}")
        with tmp.open("wb") as f, tqdm(total=total, unit="B", unit_scale=True, desc=dest.name, leave=False) as bar:
            received = 0
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                received += len(chunk)
                if max_bytes is not None and received > max_bytes:
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError(f"download exceeded max_bytes={max_bytes}")
                f.write(chunk)
                bar.update(len(chunk))
    tmp.replace(dest)
    return dest


def write_lines(path: Path, lines: Iterable[str]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as out:
        for count, line in enumerate(lines, start=1):
            out.write(line)
            if not line.endswith("\n"):
                out.write("\n")
    return count


def github_api_json(s: requests.Session, url: str) -> Any:
    assert_trusted_download_url(url)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "dq-raw-probe/1.0"}
    response = trusted_get(s, url, headers=headers, timeout=120)
    response.raise_for_status()
    assert_trusted_response_origin(response)
    return response.json()


def github_download_candidates(
    s: requests.Session,
    repo: str,
    api_dir: str,
    dest_dir: Path,
    predicate: Callable[[str], bool],
    limit: int,
) -> List[Path]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    url = f"https://api.github.com/repos/{repo}/contents/{api_dir}"
    entries = github_api_json(s, url)
    files = [entry for entry in entries if entry.get("type") == "file" and predicate(entry["name"])]
    paths: List[Path] = []
    for entry in files[:limit]:
        dest = dest_dir / entry["name"]
        download_file(s, entry["download_url"], dest, max_bytes=8 * 1024 * 1024)
        paths.append(dest)
    if not paths:
        raise RuntimeError(f"no matching files from {repo}/{api_dir}")
    return paths


def sql_quote(path: Path) -> str:
    return str(path).replace("'", "''")


def stream_gzip_lines(s: requests.Session, url: str, dest: Path, limit: int) -> int:
    assert_trusted_download_url(url)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return sum(1 for _ in dest.open("rb"))
    with trusted_get(s, url, stream=True, timeout=180) as response:
        response.raise_for_status()
        assert_trusted_response_origin(response)
        response.raw.decode_content = False
        with gzip.GzipFile(fileobj=response.raw) as gz, dest.open(
            "w", encoding="utf-8", errors="replace", newline=""
        ) as out:
            count = 0
            for raw_line in gz:
                out.write(raw_line.decode("utf-8", errors="replace"))
                count += 1
                if count >= limit:
                    break
    return count


def download_existing_or_fail(_: requests.Session, dest: Path) -> Path:
    if not dest.exists() or dest.stat().st_size == 0:
        raise FileNotFoundError(f"expected existing sample is missing: {dest}")
    return dest


def dl_csvw(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    out_dir = PROBE_ROOT / "data/csvw"
    files = {
        "test019.csv": "https://w3c.github.io/csvw/tests/test019.csv",
        "test051.csv": "https://w3c.github.io/csvw/tests/test051.csv",
        "tree-ops.tsv": "https://w3c.github.io/csvw/tests/tree-ops.tsv",
    }
    downloaded = []
    for name, url in files.items():
        downloaded.append(download_file(s, url, out_dir / name, max_bytes=1024 * 1024))
    return {"sample_path": rel(downloaded[0]), "all_files": [rel(p) for p in downloaded]}


def dl_csv_spectrum(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    out_dir = PROBE_ROOT / "data/csv_spectrum"
    wanted = ["comma_in_quotes.csv", "newlines.csv", "quotes_and_newlines.csv"]
    existing = [out_dir / name for name in wanted]
    if all(path.exists() and path.stat().st_size > 0 for path in existing):
        paths = existing
    else:
        predicates = lambda name: name in set(wanted)
        paths = github_download_candidates(s, "max-mapper/csv-spectrum", "csvs", out_dir, predicates, limit=3)
    return {"sample_path": rel(paths[0]), "all_files": [rel(p) for p in paths]}


def dl_gdelt_events(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    out_dir = PROBE_ROOT / "data/gdelt_events"
    url = "http://data.gdeltproject.org/events/20260506.export.CSV.zip"
    archive = download_file(s, url, out_dir / "20260506.export.CSV.zip", max_bytes=20 * 1024 * 1024)
    sample = out_dir / "gdelt_events_20260506_sample_1000.csv"
    with zipfile.ZipFile(archive) as zf:
        name = zf.namelist()[0]
        with zf.open(name) as raw:
            reader = io.TextIOWrapper(raw, encoding="utf-8", errors="replace")
            lines = []
            for i, line in enumerate(reader, start=1):
                lines.append(line)
                if i >= 1000:
                    break
    rows = write_lines(sample, lines)
    return {"sample_path": rel(sample), "archive_path": rel(archive), "row_count": rows}


def dl_json_test_suite(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    out_dir = PROBE_ROOT / "data/json_testsuite"
    wanted = {
        "n_object_trailing_comma.json",
        "n_array_1_true_without_comma.json",
        "i_structure_UTF-8_BOM_empty_object.json",
        "y_object_empty.json",
        "y_array_arraysWithSpaces.json",
    }
    existing = [out_dir / name for name in sorted(wanted)]
    if all(path.exists() and path.stat().st_size > 0 for path in existing):
        paths = existing
    else:
        paths = github_download_candidates(s, "nst/JSONTestSuite", "test_parsing", out_dir, lambda n: n in wanted, limit=10)
    return {"sample_path": rel(paths[0]), "all_files": [rel(p) for p in paths]}


def dl_gharchive(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    rows = stream_gzip_lines(s, spec.source_url, path, 1000)
    return {"sample_path": rel(path), "row_count": rows}


def dl_openfda(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        assert_trusted_download_url("https://api.fda.gov/drug/event.json")
        response = trusted_get(s, "https://api.fda.gov/drug/event.json", params={"limit": 10}, timeout=120)
        response.raise_for_status()
        assert_trusted_response_origin(response)
        path.write_text(json.dumps(response.json(), ensure_ascii=False, indent=2), encoding="utf-8")
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"sample_path": rel(path), "row_count": len(data.get("results", []))}


def dl_sec(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    headers = {"User-Agent": SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"}
    out = PROBE_ROOT / spec.sample_path
    idx = PROBE_ROOT / "data/sec_edgar/master_20260508.idx"
    download_file(s, spec.source_url, out, headers=headers, max_bytes=2 * 1024 * 1024)
    download_file(s, "https://www.sec.gov/Archives/edgar/daily-index/2026/QTR2/master.20260508.idx", idx, headers=headers, max_bytes=2 * 1024 * 1024)
    return {"sample_path": rel(out), "index_path": rel(idx)}


def dl_arxiv_xml(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        assert_trusted_download_url("https://export.arxiv.org/oai2")
        response = trusted_get(
            s,
            "https://export.arxiv.org/oai2",
            params={"verb": "ListRecords", "metadataPrefix": "oai_dc", "from": "2026-05-01", "until": "2026-05-01"},
            timeout=120,
        )
        response.raise_for_status()
        assert_trusted_response_origin(response)
        path.write_bytes(response.content)
    return {"sample_path": rel(path)}


def dl_stackexchange(_: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    download_existing_or_fail(_, path)
    return {"sample_path": rel(path)}


def dl_existing(_: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    download_existing_or_fail(_, path)
    return {"sample_path": rel(path)}


def dl_wikimedia_pageviews(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    rows = stream_gzip_lines(s, spec.source_url, path, 1000)
    return {"sample_path": rel(path), "row_count": rows}


def dl_loghub(_: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    download_existing_or_fail(_, path)
    return {"sample_path": rel(path)}


def dl_nyc_tlc(_: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    if path.exists() and path.stat().st_size > 0:
        return {"sample_path": rel(path)}
    local_parquet = PROJECT_ROOT / "yellow_tripdata_2026-01.parquet"
    if not local_parquet.exists():
        raise FileNotFoundError(f"missing {local_parquet}")
    con = duckdb.connect()
    con.execute(
        f"COPY (SELECT * FROM read_parquet('{sql_quote(local_parquet)}') LIMIT 1000) "
        f"TO '{sql_quote(path)}' (FORMAT PARQUET)"
    )
    con.close()
    return {"sample_path": rel(path)}


def dl_open_targets(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    out_dir = PROBE_ROOT / "data/open_targets"
    out_dir.mkdir(parents=True, exist_ok=True)
    sample = out_dir / "disease_sample_100.parquet"
    if sample.exists() and sample.stat().st_size > 0:
        return {"sample_path": rel(sample)}
    index_url = "https://ftp.ebi.ac.uk/pub/databases/opentargets/platform/25.03/output/disease/"
    assert_trusted_download_url(index_url)
    response = trusted_get(s, index_url, timeout=120)
    response.raise_for_status()
    assert_trusted_response_origin(response)
    parser = SimpleHTMLLinkParser()
    parser.feed(response.text)
    parquet_links = [link for link in parser.links if link.endswith(".parquet")]
    if not parquet_links:
        raise RuntimeError("no parquet links found in Open Targets disease directory")
    parquet_url = urljoin(index_url, parquet_links[0])
    assert_trusted_download_url(parquet_url)
    if not sample.exists() or sample.stat().st_size == 0:
        con = duckdb.connect()
        con.execute("INSTALL httpfs")
        con.execute("LOAD httpfs")
        con.execute(
            f"COPY (SELECT * FROM read_parquet('{parquet_url}') LIMIT 100) "
            f"TO '{sql_quote(sample)}' (FORMAT PARQUET)"
        )
        con.close()
    return {"sample_path": rel(sample), "source_file": parquet_url}


def dl_avro(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    out_dir = PROBE_ROOT / "data/apache_avro"
    paths = github_download_candidates(
        s,
        "apache/avro",
        "lang/java/avro/src/test/resources",
        out_dir,
        lambda n: n.endswith(".avro") or n.endswith(".avsc"),
        limit=8,
    )
    avro_files = [p for p in paths if p.suffix == ".avro"]
    if not avro_files:
        raise RuntimeError("downloaded Apache Avro resources but no .avro file found")
    return {"sample_path": rel(avro_files[0]), "all_files": [rel(p) for p in paths]}


def dl_orc(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    out_dir = PROBE_ROOT / "data/apache_orc"
    wanted = ["decimal.orc", "demo-11-zlib.orc", "nulls-at-end-snappy.orc", "orc-file-11-format.orc", "TestOrcFile.testTimestamp.orc"]
    existing = [out_dir / name for name in wanted]
    if all(path.exists() and path.stat().st_size > 0 for path in existing):
        paths = existing
    else:
        paths = github_download_candidates(
            s,
            "apache/orc",
            "examples",
            out_dir,
            lambda n: n in set(wanted),
            limit=5,
        )
    preferred = out_dir / "orc-file-11-format.orc"
    sample = preferred if preferred.exists() and preferred.stat().st_size > 0 else paths[0]
    return {"sample_path": rel(sample), "all_files": [rel(p) for p in paths]}


def dl_worldbank_excel(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    download_file(s, spec.source_url, path, max_bytes=10 * 1024 * 1024)
    return {"sample_path": rel(path)}


def dl_noaa(_: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    download_existing_or_fail(_, path)
    return {"sample_path": rel(path)}


def dl_usgs_geojson(s: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    download_file(s, spec.source_url, path, max_bytes=5 * 1024 * 1024)
    return {"sample_path": rel(path)}


def dl_osm(_: requests.Session, spec: DatasetSpec) -> Dict[str, Any]:
    path = PROBE_ROOT / spec.sample_path
    download_existing_or_fail(_, path)
    return {"sample_path": rel(path)}


DOWNLOADERS: Dict[str, Callable[[requests.Session, DatasetSpec], Dict[str, Any]]] = {
    "csvw": dl_csvw,
    "csv_spectrum": dl_csv_spectrum,
    "gdelt_events": dl_gdelt_events,
    "json_testsuite": dl_json_test_suite,
    "gharchive": dl_gharchive,
    "openfda": dl_openfda,
    "sec": dl_sec,
    "arxiv_xml": dl_arxiv_xml,
    "stackexchange": dl_stackexchange,
    "existing": dl_existing,
    "wikimedia_pageviews": dl_wikimedia_pageviews,
    "loghub": dl_loghub,
    "nyc_tlc": dl_nyc_tlc,
    "open_targets": dl_open_targets,
    "avro": dl_avro,
    "orc": dl_orc,
    "worldbank_excel": dl_worldbank_excel,
    "noaa": dl_noaa,
    "usgs_geojson": dl_usgs_geojson,
    "osm": dl_osm,
}


def detect_encoding_flags(path: Path) -> Dict[str, Any]:
    raw = path.read_bytes()
    return {
        "has_utf8_bom": raw.startswith(b"\xef\xbb\xbf"),
        "non_ascii_bytes": sum(1 for b in raw if b >= 128),
    }


def csv_field_counts(path: Path, delimiter: str, max_rows: int = 2000) -> Counter:
    counts: Counter = Counter()
    with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f, delimiter=delimiter)
        for i, row in enumerate(reader, start=1):
            counts[len(row)] += 1
            if i >= max_rows:
                break
    return counts


def pct(count: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round(count * 100.0 / total, 2)


def count_pct(count: int, total: int) -> str:
    return f"{count}/{total} ({pct(count, total)}%)"


def counter_frequency(counter: Counter, total: Optional[int] = None, limit: int = 8) -> str:
    total = total if total is not None else sum(counter.values())
    if total <= 0:
        return ""
    parts = [f"{key}={count_pct(value, total)}" for key, value in counter.most_common(limit)]
    if len(counter) > limit:
        parts.append(f"other_keys={len(counter) - limit}")
    return ", ".join(parts)


def non_dominant_count(counter: Counter) -> int:
    if not counter:
        return 0
    return sum(counter.values()) - counter.most_common(1)[0][1]


def verify_csvw(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    paths = [PROBE_ROOT / p for p in info["all_files"]]
    evidence = []
    total_rows = 0
    files_with_shape_variation = 0
    has_headerless = False
    has_tsv = False
    for path in paths:
        delimiter = "\t" if path.suffix == ".tsv" else ","
        counts = csv_field_counts(path, delimiter)
        rows = sum(counts.values())
        total_rows += rows
        files_with_shape_variation += int(len(counts) > 1)
        first_line = path.read_text(encoding="utf-8", errors="replace").splitlines()[0] if path.exists() else ""
        if path.name == "tree-ops.tsv":
            has_tsv = True
        if path.name == "test019.csv":
            has_headerless = True
        evidence.append(f"{path.name}: delimiter={repr(delimiter)}, field_counts={dict(counts)}, first_line={first_line[:80]!r}")
    status = "Verified" if has_headerless and has_tsv and evidence else "Partial"
    frequency = f"files={len(paths)}; TSV files={count_pct(int(has_tsv), len(paths))}; headerless candidate files={count_pct(int(has_headerless), len(paths))}; files_with_row_shape_variation={count_pct(files_with_shape_variation, len(paths))}; parsed_rows={total_rows}"
    return {"status": status, "metrics": {"files": len(paths), "rows": total_rows, "files_with_row_shape_variation": files_with_shape_variation, "has_headerless_candidate": has_headerless, "has_tsv": has_tsv}, "evidence": "; ".join(evidence), "frequency": frequency}


def verify_csv_spectrum(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    paths = [PROBE_ROOT / p for p in info["all_files"]]
    quoted_newline_files = 0
    total_rows = 0
    files_with_shape_variation = 0
    evidence = []
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        counts = csv_field_counts(path, ",")
        rows = sum(counts.values())
        total_rows += rows
        files_with_shape_variation += int(len(counts) > 1)
        has_quote_newline = bool(re.search(r'"[^"]*\n[^"]*"', text))
        quoted_newline_files += int(has_quote_newline)
        evidence.append(f"{path.name}: rows={rows}, field_counts={dict(counts)}, quoted_newline={has_quote_newline}")
    status = "Verified" if quoted_newline_files else "Partial"
    frequency = f"quoted_newline_files={count_pct(quoted_newline_files, len(paths))}; files_with_row_shape_variation={count_pct(files_with_shape_variation, len(paths))}; parsed_rows={total_rows}"
    return {"status": status, "metrics": {"files": len(paths), "rows": total_rows, "quoted_newline_files": quoted_newline_files, "files_with_row_shape_variation": files_with_shape_variation}, "evidence": "; ".join(evidence), "frequency": frequency}


def verify_gdelt_events(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    counts = csv_field_counts(path, "\t")
    encoding = detect_encoding_flags(path)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    non_ascii_lines = sum(any(ord(ch) > 127 for ch in line) for line in lines)
    rows = sum(counts.values())
    stable_shape = len(counts) == 1
    dominant_rows = rows - non_dominant_count(counts)
    frequency = f"stable_field_count_rows={count_pct(dominant_rows, rows)}; non_ascii_lines={count_pct(non_ascii_lines, rows)}; field_count_distribution={dict(counts)}"
    return {
        "status": "Verified" if rows >= 100 and stable_shape else "Partial",
        "metrics": {"rows": rows, "field_counts": dict(counts), "stable_field_count_rows": dominant_rows, "non_ascii_lines": non_ascii_lines, **encoding},
        "evidence": f"{rows} rows; tab field count distribution {dict(counts)}; non_ascii_bytes={encoding['non_ascii_bytes']}",
        "frequency": frequency,
    }


def verify_json_testsuite(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    valid_ok = 0
    invalid_failed = 0
    implementation_defined = 0
    evidence = []
    for rel_path in info["all_files"]:
        path = PROBE_ROOT / rel_path
        name = path.name
        try:
            json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
            parsed = True
        except Exception:
            parsed = False
        if name.startswith("y_") and parsed:
            valid_ok += 1
        elif name.startswith("n_") and not parsed:
            invalid_failed += 1
        elif name.startswith("i_"):
            implementation_defined += 1
        evidence.append(f"{name}: parsed={parsed}")
    status = "Verified" if valid_ok and invalid_failed else "Partial"
    total = valid_ok + invalid_failed + implementation_defined
    frequency = f"valid_json_parsed={count_pct(valid_ok, total)}; invalid_json_rejected={count_pct(invalid_failed, total)}; implementation_defined_cases={count_pct(implementation_defined, total)}"
    return {
        "status": status,
        "metrics": {"valid_ok": valid_ok, "invalid_failed": invalid_failed, "implementation_defined": implementation_defined},
        "evidence": "; ".join(evidence),
        "frequency": frequency,
    }


def nested_keys(obj: Any, depth: int = 0, max_depth: int = 8) -> List[str]:
    if depth >= max_depth:
        return []
    keys: List[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            keys.append(str(key))
            keys.extend(f"{key}.{child}" for child in nested_keys(value, depth + 1, max_depth))
    elif isinstance(obj, list) and obj:
        keys.extend(f"[].{child}" for child in nested_keys(obj[0], depth + 1, max_depth))
    return keys


def verify_openfda(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    data = json.loads((PROBE_ROOT / info["sample_path"]).read_text(encoding="utf-8"))
    rows = data.get("results", [])
    patient_keysets = {tuple(sorted(row.get("patient", {}).keys())) for row in rows}
    drug_counts = [len(row.get("patient", {}).get("drug", [])) for row in rows]
    reaction_counts = [len(row.get("patient", {}).get("reaction", [])) for row in rows]
    multi_drug = sum(count > 1 for count in drug_counts)
    multi_reaction = sum(count > 1 for count in reaction_counts)
    status = "Verified" if rows and len(patient_keysets) > 1 and max(drug_counts or [0]) > 1 else "Partial"
    frequency = f"records_with_multiple_drugs={count_pct(multi_drug, len(rows))}; records_with_multiple_reactions={count_pct(multi_reaction, len(rows))}; patient_keysets={len(patient_keysets)} over {len(rows)} records"
    return {
        "status": status,
        "metrics": {
            "rows": len(rows),
            "patient_keysets": len(patient_keysets),
            "records_with_multiple_drugs": multi_drug,
            "records_with_multiple_reactions": multi_reaction,
            "drug_count_min": min(drug_counts or [0]),
            "drug_count_max": max(drug_counts or [0]),
            "reaction_count_min": min(reaction_counts or [0]),
            "reaction_count_max": max(reaction_counts or [0]),
        },
        "evidence": f"{len(rows)} records; patient_keysets={len(patient_keysets)}; drug_counts={drug_counts}; reaction_counts={reaction_counts}",
        "frequency": frequency,
    }


def verify_sec(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    data = json.loads((PROBE_ROOT / info["sample_path"]).read_text(encoding="utf-8"))
    recent = data.get("filings", {}).get("recent", {})
    lengths = {key: len(value) for key, value in recent.items() if isinstance(value, list)}
    idx_path = PROBE_ROOT / info.get("index_path", "data/sec_edgar/master_20260508.idx")
    idx_lines = idx_path.read_text(encoding="utf-8", errors="replace").splitlines() if idx_path.exists() else []
    data_lines = [line for line in idx_lines if "|" in line and not line.startswith("CIK|")]
    bad_pipe = sum(len(line.split("|")) != 5 for line in data_lines)
    aligned_arrays = len(lengths) if lengths and len(set(lengths.values())) == 1 else 0
    status = "Verified" if lengths and len(set(lengths.values())) == 1 and data_lines and bad_pipe == 0 else "Partial"
    frequency = f"aligned_recent_arrays={count_pct(aligned_arrays, len(lengths))}; malformed_idx_rows={count_pct(bad_pipe, len(data_lines))}"
    return {
        "status": status,
        "metrics": {"recent_arrays": len(lengths), "aligned_recent_arrays": aligned_arrays, "recent_length_values": sorted(set(lengths.values())), "idx_rows": len(data_lines), "bad_pipe_rows": bad_pipe},
        "evidence": f"recent arrays length values={sorted(set(lengths.values()))}; IDX rows={len(data_lines)}, bad_pipe_rows={bad_pipe}",
        "frequency": frequency,
    }


def verify_gharchive(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    types = Counter(event.get("type") for event in events)
    payload_keysets = {tuple(sorted(event.get("payload", {}).keys())) for event in events}
    ids = [event.get("id") for event in events]
    duplicate_ids = len(ids) - len(set(ids))
    status = "Verified" if len(events) >= 100 and len(types) > 1 and len(payload_keysets) > 1 else "Partial"
    frequency = f"event_type_distribution={counter_frequency(types, len(events))}; payload_keysets={len(payload_keysets)} over {len(events)} events; duplicate_ids={count_pct(duplicate_ids, len(events))}"
    return {
        "status": status,
        "metrics": {"rows": len(events), "event_types": len(types), "payload_keysets": len(payload_keysets), "duplicate_ids": duplicate_ids},
        "evidence": f"{len(events)} events; types={dict(types.most_common(8))}; payload_keysets={len(payload_keysets)}; duplicate_ids={duplicate_ids}",
        "frequency": frequency,
    }


def verify_xml_basic(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    root = ET.parse(path).getroot()
    rows = root.findall(".//row")
    attrs = Counter()
    html_like = 0
    missing_owner = 0
    for row in rows:
        attrs.update(row.attrib.keys())
        body = row.attrib.get("Body", "")
        html_like += int("<" in body and ">" in body)
        missing_owner += int("OwnerUserId" not in row.attrib)
    status = "Verified" if rows and html_like else "Partial"
    frequency = f"html_like_body_rows={count_pct(html_like, len(rows))}; missing_owner_rows={count_pct(missing_owner, len(rows))}; unique_attribute_names={len(attrs)}"
    return {
        "status": status,
        "metrics": {"rows": len(rows), "unique_attrs": len(attrs), "html_like_body_rows": html_like, "missing_owner_rows": missing_owner},
        "evidence": f"{len(rows)} XML row elements; unique_attrs={len(attrs)}; html_like_body_rows={html_like}; missing_owner_rows={missing_owner}",
        "frequency": frequency,
    }


def verify_arxiv_xml(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    root = ET.parse(path).getroot()
    tags = [elem.tag for elem in root.iter()]
    namespaces = sorted({tag.split("}")[0].strip("{") for tag in tags if tag.startswith("{")})
    records = [tag for tag in tags if tag.endswith("record")]
    errors = [elem.text for elem in root.iter() if elem.tag.endswith("error")]
    status = "Verified" if namespaces and (records or errors) else "Partial"
    total_elements = len(tags)
    frequency = f"namespaced_elements={count_pct(sum(tag.startswith('{') for tag in tags), total_elements)}; record_elements={count_pct(len(records), total_elements)}; error_elements={count_pct(len(errors), total_elements)}"
    return {
        "status": status,
        "metrics": {"elements": total_elements, "namespaces": len(namespaces), "record_elements": len(records), "error_elements": len(errors)},
        "evidence": f"namespaces={namespaces}; record_elements={len(records)}; error_elements={len(errors)}",
        "frequency": frequency,
    }


def verify_text_field_counts(path: Path) -> Tuple[int, Dict[int, int], List[str]]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    counts = Counter(len(line.split()) for line in lines if line.strip())
    return len(lines), dict(counts), lines[:5]


def verify_wikimedia_pageviews(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    rows, counts, lines = verify_text_field_counts(path)
    non_ascii = sum(any(ord(ch) > 127 for ch in line) for line in path.read_text(encoding="utf-8", errors="replace").splitlines())
    status = "Verified" if rows >= 100 and set(counts) == {4} else "Partial"
    dominant_rows = rows - non_dominant_count(Counter(counts))
    frequency = f"stable_4_field_rows={count_pct(counts.get(4, 0), rows)}; non_ascii_lines={count_pct(non_ascii, rows)}; field_count_distribution={counts}"
    return {"status": status, "metrics": {"rows": rows, "field_counts": counts, "stable_4_field_rows": counts.get(4, 0), "non_ascii_lines": non_ascii}, "evidence": f"{rows} rows; field_counts={counts}; non_ascii_lines={non_ascii}", "frequency": frequency}


def verify_loghub(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    pattern = re.compile(r"^\[[^\]]+\] \[([^\]]+)\] .+")
    levels = Counter()
    failures = 0
    for line in lines:
        match = pattern.match(line)
        if match:
            levels[match.group(1)] += 1
        else:
            failures += 1
    status = "Verified" if lines and failures == 0 and levels else "Partial"
    frequency = f"parse_success={count_pct(len(lines) - failures, len(lines))}; parse_failures={count_pct(failures, len(lines))}; level_distribution={counter_frequency(levels, len(lines))}"
    return {"status": status, "metrics": {"rows": len(lines), "parse_failures": failures, "levels": dict(levels)}, "evidence": f"{len(lines)} rows; parse_failures={failures}; levels={dict(levels)}", "frequency": frequency}


def verify_parquet(path: Path) -> Tuple[int, List[str], Dict[str, str]]:
    pf = pq.ParquetFile(path)
    schema = pf.schema_arrow
    return pf.metadata.num_rows, schema.names, {field.name: str(field.type) for field in schema}


def verify_nyc_tlc(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    rows, cols, types = verify_parquet(path)
    df = pd.read_parquet(path)
    metrics = {
        "rows": rows,
        "columns": len(cols),
        "zero_distance": int((df["trip_distance"] == 0).sum()),
        "negative_fare": int((df["fare_amount"] < 0).sum()),
        "zero_passenger": int((df["passenger_count"] == 0).sum()) if "passenger_count" in df else None,
    }
    status = "Verified" if rows and metrics["columns"] >= 10 and (metrics["zero_distance"] or metrics["negative_fare"]) else "Partial"
    frequency = f"zero_distance={count_pct(metrics['zero_distance'], rows)}; negative_fare={count_pct(metrics['negative_fare'], rows)}; zero_passenger={count_pct(metrics['zero_passenger'] or 0, rows)}"
    return {"status": status, "metrics": metrics, "evidence": f"{rows} rows, {len(cols)} columns; zero_distance={metrics['zero_distance']}; negative_fare={metrics['negative_fare']}; zero_passenger={metrics['zero_passenger']}", "frequency": frequency}


def verify_open_targets(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    rows, cols, types = verify_parquet(path)
    nested_cols = [name for name, typ in types.items() if any(token in typ for token in ["list<", "struct<", "map<"])]
    status = "Verified" if rows and cols else "Partial"
    frequency = f"nested_columns={count_pct(len(nested_cols), len(cols))}; sampled_rows={rows}"
    return {"status": status, "metrics": {"rows": rows, "columns": len(cols), "nested_columns": len(nested_cols)}, "evidence": f"{rows} rows; {len(cols)} columns; nested_columns={nested_cols[:8]}", "frequency": frequency}


def verify_avro(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    avro_path = PROBE_ROOT / info["sample_path"]
    with avro_path.open("rb") as f:
        reader = fastavro.reader(f)
        schema = reader.writer_schema
        records = []
        for i, record in enumerate(reader):
            records.append(record)
            if i >= 99:
                break
    fields = schema.get("fields", []) if isinstance(schema, dict) else []
    logical_or_complex = [field for field in fields if isinstance(field.get("type"), (dict, list))]
    status = "Verified" if records and fields else "Partial"
    frequency = f"sampled_records={len(records)}; complex_or_union_fields={count_pct(len(logical_or_complex), len(fields))}"
    return {"status": status, "metrics": {"sampled_records": len(records), "fields": len(fields), "complex_or_union_fields": len(logical_or_complex)}, "evidence": f"sampled_records={len(records)}; fields={[field.get('name') for field in fields[:10]]}; complex_or_union_fields={len(logical_or_complex)}", "frequency": frequency}


def verify_orc(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    if arrow_orc is None:
        return {"status": "Partial", "metrics": {"readable": False}, "evidence": "pyarrow.orc is unavailable; file retained only"}
    of = arrow_orc.ORCFile(path)
    schema = of.schema
    rows = of.nrows
    schema_text = str(schema)
    nested_fields = schema_text.count("struct<") + schema_text.count("list<") + schema_text.count("map<")
    decimal_fields = schema_text.count("decimal")
    timestamp_fields = schema_text.count("timestamp")
    status = "Verified" if rows is not None and len(schema) else "Partial"
    frequency = f"rows={rows}; top_level_columns={len(schema)}; nested_type_mentions={nested_fields}; decimal_type_mentions={decimal_fields}; timestamp_type_mentions={timestamp_fields}"
    return {"status": status, "metrics": {"rows": rows, "columns": len(schema), "nested_type_mentions": nested_fields, "decimal_type_mentions": decimal_fields, "timestamp_type_mentions": timestamp_fields, "schema": schema_text}, "evidence": f"rows={rows}; columns={len(schema)}; nested_type_mentions={nested_fields}; decimal_type_mentions={decimal_fields}; timestamp_type_mentions={timestamp_fields}", "frequency": frequency}


def verify_worldbank_excel(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    suffix = path.suffix.lower()
    engine = "xlrd" if suffix == ".xls" else None
    workbook = pd.ExcelFile(path, engine=engine)
    sheet_names = workbook.sheet_names
    preview = pd.read_excel(path, sheet_name=sheet_names[0], engine=engine, nrows=20, header=None)
    blank_cells = int(preview.isna().sum().sum())
    mixed_types = sum(preview[col].map(lambda value: type(value).__name__).nunique(dropna=True) > 1 for col in preview.columns)
    status = "Verified" if sheet_names and (blank_cells or mixed_types) else "Partial"
    total_cells = int(preview.shape[0] * preview.shape[1])
    frequency = f"sheets={len(sheet_names)}; blank_cells={count_pct(blank_cells, total_cells)}; mixed_type_columns={count_pct(mixed_types, len(preview.columns))}"
    return {"status": status, "metrics": {"sheets": len(sheet_names), "preview_rows": len(preview), "preview_cols": len(preview.columns), "preview_cells": total_cells, "blank_cells": blank_cells, "mixed_type_columns": mixed_types}, "evidence": f"sheets={sheet_names}; preview_shape={preview.shape}; blank_cells={blank_cells}; mixed_type_columns={mixed_types}", "frequency": frequency}


def verify_noaa(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    path = PROBE_ROOT / info["sample_path"]
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    lengths = Counter(len(line) for line in lines)
    elements = Counter(line[17:21] for line in lines if len(line) >= 21)
    missing_lines = sum("-9999" in line for line in lines)
    status = "Verified" if lines and len(lengths) == 1 and missing_lines else "Partial"
    stable_length_rows = lengths.most_common(1)[0][1] if lengths else 0
    frequency = f"stable_line_length_rows={count_pct(stable_length_rows, len(lines))}; missing_marker_lines={count_pct(missing_lines, len(lines))}; element_distribution={counter_frequency(elements, len(lines))}"
    return {"status": status, "metrics": {"rows": len(lines), "line_lengths": dict(lengths), "stable_line_length_rows": stable_length_rows, "elements": dict(elements), "missing_marker_lines": missing_lines}, "evidence": f"{len(lines)} rows; line_lengths={dict(lengths)}; elements={dict(elements)}; missing_marker_lines={missing_lines}", "frequency": frequency}


def verify_archive(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    files: List[Path] = []
    sample_path = PROBE_ROOT / info["sample_path"]
    archive_path = PROBE_ROOT / info.get("archive_path", info["sample_path"])
    if archive_path.suffix == ".zip":
        with zipfile.ZipFile(archive_path) as zf:
            names = zf.namelist()
    elif archive_path.name.endswith(".tar.gz"):
        with tarfile.open(archive_path, "r:gz") as tf:
            names = [member.name for member in tf.getmembers()]
    else:
        names = [sample_path.name]
    executable_like = [name for name in names if name.lower().endswith((".exe", ".sh", ".bat", ".cmd", ".app"))]
    traversal = [name for name in names if name.startswith("/") or ".." in Path(name).parts]
    status = "Verified" if names and not executable_like and not traversal else "Partial"
    frequency = f"archive_members={len(names)}; executable_like_members={count_pct(len(executable_like), len(names))}; path_traversal_like_members={count_pct(len(traversal), len(names))}"
    return {"status": status, "metrics": {"members": len(names), "executable_like": len(executable_like), "path_traversal_like": len(traversal)}, "evidence": f"members={names[:10]}; executable_like={executable_like}; path_traversal_like={traversal}", "frequency": frequency}


def verify_usgs_geojson(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    data = json.loads((PROBE_ROOT / info["sample_path"]).read_text(encoding="utf-8"))
    features = data.get("features", [])
    geometry_types = Counter((feature.get("geometry") or {}).get("type") for feature in features)
    missing_geometry = sum(not feature.get("geometry") for feature in features)
    properties_keys = {tuple(sorted((feature.get("properties") or {}).keys())) for feature in features}
    status = "Verified" if data.get("type") == "FeatureCollection" and features else "Partial"
    frequency = f"geometry_type_distribution={counter_frequency(geometry_types, len(features))}; missing_geometry={count_pct(missing_geometry, len(features))}; property_keysets={len(properties_keys)} over {len(features)} features"
    return {"status": status, "metrics": {"features": len(features), "geometry_types": dict(geometry_types), "property_keysets": len(properties_keys), "missing_geometry": missing_geometry}, "evidence": f"type={data.get('type')}; features={len(features)}; geometry_types={dict(geometry_types)}; property_keysets={len(properties_keys)}; missing_geometry={missing_geometry}", "frequency": frequency}


def verify_osm(spec: DatasetSpec, info: Dict[str, Any]) -> Dict[str, Any]:
    data = json.loads((PROBE_ROOT / info["sample_path"]).read_text(encoding="utf-8"))
    elements = data.get("elements", [])
    types = Counter(element.get("type") for element in elements)
    tagged = sum("tags" in element for element in elements)
    missing_tags = len(elements) - tagged
    node_missing_lat_lon = sum(element.get("type") == "node" and ("lat" not in element or "lon" not in element) for element in elements)
    status = "Verified" if elements and len(types) > 1 and tagged else "Partial"
    node_count = types.get("node", 0)
    frequency = f"element_type_distribution={counter_frequency(types, len(elements))}; tagged_elements={count_pct(tagged, len(elements))}; missing_tags={count_pct(missing_tags, len(elements))}; node_missing_lat_lon={count_pct(node_missing_lat_lon, node_count)}"
    return {"status": status, "metrics": {"elements": len(elements), "element_types": dict(types), "tagged": tagged, "missing_tags": missing_tags, "node_missing_lat_lon": node_missing_lat_lon}, "evidence": f"elements={len(elements)}; types={dict(types)}; tagged={tagged}; missing_tags={missing_tags}; node_missing_lat_lon={node_missing_lat_lon}", "frequency": frequency}


VERIFY: Dict[str, Callable[[DatasetSpec, Dict[str, Any]], Dict[str, Any]]] = {
    "csvw": verify_csvw,
    "csv_spectrum": verify_csv_spectrum,
    "gdelt_events": verify_gdelt_events,
    "json_testsuite": verify_json_testsuite,
    "openfda": verify_openfda,
    "sec": verify_sec,
    "gharchive": verify_gharchive,
    "stackexchange": verify_xml_basic,
    "arxiv_xml": verify_arxiv_xml,
    "wikimedia_pageviews": verify_wikimedia_pageviews,
    "loghub": verify_loghub,
    "nyc_tlc": verify_nyc_tlc,
    "open_targets": verify_open_targets,
    "avro": verify_avro,
    "orc": verify_orc,
    "worldbank_excel": verify_worldbank_excel,
    "noaa": verify_noaa,
    "archive": verify_archive,
    "usgs_geojson": verify_usgs_geojson,
    "osm": verify_osm,
}


DATASETS: List[DatasetSpec] = [
    DatasetSpec("csvw_dialect", "CSV", "Dialect & layout", ("delimiter/header/encoding/BOM", "comment rows", "header absent"), "W3C CSVW Test Cases", "https://w3c.github.io/csvw/tests/", "data/csvw/test019.csv", "csvw", "csvw", "Official W3C test corpus", "Multiple CSV/TSV dialect samples parse with expected row shapes."),
    DatasetSpec("csv_spectrum_edges", "CSV", "Dialect & layout", ("quoted field/newline/embedded separator",), "csv-spectrum", "https://github.com/max-mapper/csv-spectrum", "data/csv_spectrum/quotes_and_newlines.csv", "csv_spectrum", "csv_spectrum", "Widely used parser edge-case corpus", "Quoted newline and embedded separator files exist and parse."),
    DatasetSpec("gdelt_events", "CSV", "Semantics", ("mixed types", "timestamp fields", "large compressed CSV snapshot"), "GDELT Event Files", "http://data.gdeltproject.org/events/20260506.export.CSV.zip", "data/gdelt_events/gdelt_events_20260506_sample_1000.csv", "gdelt_events", "gdelt_events", "Public production event dataset", "Compressed CSV sample has stable row shape and non-ASCII/timestamp fields."),
    DatasetSpec("json_testsuite", "JSON / JSONL", "Syntax", ("malformed JSON", "trailing comma", "BOM/unicode parser cases"), "JSONTestSuite", "https://github.com/nst/JSONTestSuite", "data/json_testsuite/n_object_trailing_comma.json", "json_testsuite", "json_testsuite", "Public parser conformance corpus", "Official valid files parse and official invalid files fail parser."),
    DatasetSpec("openfda_drug_event", "JSON / JSONL", "Structure", ("missing keys", "nested arrays", "optional objects"), "openFDA Drug Event API", "https://api.fda.gov/drug/event.json?limit=10", "data/openfda_drug_event/drug_event_limit_10.json", "openfda", "openfda", "Official FDA API", "Nested patient/drug/reaction structures vary across records."),
    DatasetSpec("sec_edgar", "JSON / JSONL", "Transport", ("API JSON", "array alignment", "pipe-delimited index", "date validation"), "SEC EDGAR data APIs", "https://data.sec.gov/submissions/CIK0000320193.json", "data/sec_edgar/CIK0000320193_submissions.json", "sec", "sec", "Official SEC API", "Recent filings arrays align and daily index rows have stable pipe-delimited shape."),
    DatasetSpec("gharchive", "JSON / JSONL", "Structure", ("JSONL streaming", "event type drift", "payload schema variation"), "GH Archive", "https://data.gharchive.org/2026-05-01-0.json.gz", "data/gharchive/gharchive_2026_05_01_00_sample_1000.jsonl", "gharchive", "gharchive", "Widely used public GitHub event archive", "Event types and payload keysets vary in one hourly sample."),
    DatasetSpec("stackexchange_xml", "XML", "Content", ("XML row attributes", "escaped markup", "embedded HTML text", "nullable attributes"), "Stack Exchange Data Dump", "https://archive.org/download/stackexchange/webmasters.meta.stackexchange.com.7z", "data/stackexchange_xml/posts_sample.xml", "stackexchange", "stackexchange", "Stack Exchange dump hosted by Internet Archive", "Posts XML has row attributes, embedded HTML, and missing optional attrs."),
    DatasetSpec("arxiv_oai_xml", "XML", "Validation", ("namespaces", "OAI-PMH envelope", "schema/prefix handling"), "arXiv OAI-PMH", "https://export.arxiv.org/oai2", "data/arxiv_oai/arxiv_oai_2026_05_01.xml", "arxiv_xml", "arxiv_xml", "Official arXiv OAI-PMH endpoint", "OAI-PMH XML includes namespaces and records or explicit API error envelope."),
    DatasetSpec("wikimedia_pageviews", "TXT / log", "Streaming", ("gzip text batches", "field-count validation", "Unicode title handling"), "Wikimedia Pageviews", "https://dumps.wikimedia.org/other/pageviews/2026/2026-05/pageviews-20260501-000000.gz", "data/wikimedia_pageviews/pageviews_20260501_00_sample_1000.txt", "wikimedia_pageviews", "wikimedia_pageviews", "Official Wikimedia dumps", "Hourly text gzip sample has stable 4-field rows."),
    DatasetSpec("loghub_apache", "TXT / log", "Layout", ("heterogeneous templates", "log levels", "timestamp extraction", "free-text tails"), "LogHub Apache", "https://zenodo.org/records/1147681/files/Apache.tar.gz?download=1", "data/loghub_apache/apache_sample_100.log", "loghub", "loghub", "LogHub research benchmark on Zenodo", "Apache log sample parses into timestamp, level, message."),
    DatasetSpec("nyc_tlc_yellow_tripdata", "Parquet", "Schema", ("schema/type validation", "numeric outliers", "month file sample"), "NYC TLC Trip Record Data", "local yellow_tripdata_2026-01.parquet", "data/nyc_tlc/yellow_tripdata_2026_01_sample_1000.parquet", "nyc_tlc", "nyc_tlc", "Official NYC TLC data", "Parquet schema reads and sample contains measured DQ anomalies."),
    DatasetSpec("open_targets_disease", "Parquet", "Layout", ("partitioned directory", "remote selective read", "nested columns"), "Open Targets Disease Parquet", "https://ftp.ebi.ac.uk/pub/databases/opentargets/platform/25.03/output/disease/", "data/open_targets/disease_sample_100.parquet", "open_targets", "open_targets", "Open Targets public data downloads", "Remote Parquet directory yields a small local Parquet sample."),
    DatasetSpec("apache_avro_examples", "Avro", "Compatibility", ("object container file", "writer schema", "complex/union/logical fields if present"), "Apache Avro test resources", "https://github.com/apache/avro", "data/apache_avro/weather.avro", "avro", "avro", "Official Apache Avro repository", "Official Avro container sample reads with writer schema."),
    DatasetSpec("apache_orc_examples", "ORC", "Compatibility", ("decimals/timestamps/null placement", "stripes/compression/version examples"), "Apache ORC examples", "https://github.com/apache/orc/tree/main/examples", "data/apache_orc/decimal.orc", "orc", "orc", "Official Apache ORC repository", "Official ORC file reads with schema if local Arrow supports ORC."),
    DatasetSpec("worldbank_wdi_excel", "XLSX", "Workbook structure", ("workbook sheets", "header offset", "blank cells", "mixed cell types/date serials"), "World Bank API Excel download", "https://api.worldbank.org/v2/country/ind/indicator/SI.POV.DDAY?source=2&downloadformat=excel", "data/worldbank/pop_india.xls", "worldbank_excel", "worldbank_excel", "Official World Bank API", "Downloaded Excel workbook has sheet structure and mixed/blanks in preview."),
    DatasetSpec("uci_online_retail", "XLSX", "Cell semantics", ("date parsing", "blanks", "mixed business rows", "duplicates"), "UCI Online Retail", "https://archive.ics.uci.edu/static/public/352/online+retail.zip", "data/uci_online_retail/online_retail_sample_1000.xlsx", "existing", "worldbank_excel", "Official UCI repository", "Existing XLSX sample is reused for Excel parser checks."),
    DatasetSpec("noaa_ghcn_daily", "Fixed-width", "Layout", ("column offsets", "fixed line length", "missing sentinels", "domain flags"), "NOAA GHCN Daily", "https://www.ncei.noaa.gov/pub/data/ghcn/daily/", "data/noaa_ghcn/VM000048900_sample_200_lines.dly", "noaa", "noaa", "Official NOAA/NCEI dataset", "Fixed-width station sample has stable line length and sentinel values."),
    DatasetSpec("gdelt_archive_integrity", "Compressed archives", "Integrity", ("zip member listing", "checksum where available", "path traversal/executable check"), "GDELT Event ZIP", "http://data.gdeltproject.org/events/20260506.export.CSV.zip", "data/gdelt_events/20260506.export.CSV.zip", "gdelt_events", "archive", "Public GDELT archive", "Archive lists data file only and has no executable/path traversal member."),
    DatasetSpec("usgs_geojson", "Geospatial structured", "GeoJSON family", ("FeatureCollection", "geometry variants", "properties", "bbox/detail-style fields"), "USGS Earthquake GeoJSON Feed", "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson", "data/usgs_geojson/all_day.geojson", "usgs_geojson", "usgs_geojson", "Official USGS feed", "GeoJSON FeatureCollection has feature geometries and property keysets."),
    DatasetSpec("osm_overpass_hoankiem", "Geospatial structured", "OSM family", ("node/way/relation", "sparse tags", "relation depth"), "OSM Overpass Hoan Kiem", "https://overpass-api.de/api/interpreter", "data/osm_overpass/hoankiem_osm_sample.json", "osm", "osm", "OpenStreetMap Overpass API", "OSM JSON sample has node/way/relation heterogeneity and missing tags."),
]


def run_downloads() -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    ensure_dirs()
    s = session()
    matrix_rows: List[Dict[str, Any]] = []
    infos: Dict[str, Dict[str, Any]] = {}
    for spec in DATASETS:
        log(f"download/check {spec.dataset_id}")
        base = spec.__dict__.copy()
        base["scenarios"] = "; ".join(spec.scenarios)
        source_security = source_trust_result(spec.source_url)
        base.update(
            {
                "source_security_status": source_security["status"],
                "source_security_notes": source_security["notes"],
                "download_safety_status": "",
                "download_safety_notes": "",
                "sha256": "",
            }
        )
        if source_security["status"] == "Failed":
            error = f"source security failed: {source_security['notes']}"
            infos[spec.dataset_id] = {"error": error, "sample_path": spec.sample_path}
            base.update(
                {
                    "local_sample": spec.sample_path,
                    "download_status": "source_security_failed",
                    "download_error": error,
                    "size_bytes": 0,
                }
            )
            matrix_rows.append(base)
            continue
        try:
            info = DOWNLOADERS[spec.downloader](s, spec)
            safety = post_download_safety_check(info)
            base.update(
                {
                    "download_safety_status": safety["status"],
                    "download_safety_notes": safety["notes"],
                    "sha256": safety["sha256"],
                }
            )
            if safety["status"] == "Failed":
                raise RuntimeError(f"download safety failed: {safety['notes']}")
            infos[spec.dataset_id] = info
            base.update(
                {
                    "local_sample": info.get("sample_path", spec.sample_path),
                    "download_status": "ok",
                    "download_error": "",
                    "size_bytes": size_bytes(PROBE_ROOT / info.get("sample_path", spec.sample_path)),
                }
            )
        except Exception as exc:
            infos[spec.dataset_id] = {"error": str(exc), "sample_path": spec.sample_path}
            base.update(
                {
                    "local_sample": spec.sample_path,
                    "download_status": "failed",
                    "download_error": str(exc),
                    "size_bytes": 0,
                }
            )
        matrix_rows.append(base)
    return matrix_rows, infos


def run_verification(infos: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for spec in DATASETS:
        info = infos.get(spec.dataset_id, {})
        base = {
            "dataset_id": spec.dataset_id,
            "data_type": spec.data_type,
            "scenario_group": spec.scenario_group,
            "scenarios": "; ".join(spec.scenarios),
            "scenario_meaning": SCENARIO_MEANINGS.get(spec.dataset_id, ""),
            "pass_example": SCENARIO_EXAMPLES.get(spec.dataset_id, {}).get("good", ""),
            "violation_example": SCENARIO_EXAMPLES.get(spec.dataset_id, {}).get("violation", ""),
            "source_name": spec.source_name,
            "sample_path": info.get("sample_path", spec.sample_path),
        }
        if "error" in info:
            rows.append({**base, "status": "Failed", "metrics_json": "{}", "frequency_summary": "", "evidence": "", "error": info["error"]})
            continue
        try:
            result = VERIFY[spec.verifier](spec, info)
            rows.append(
                {
                    **base,
                    "status": result["status"],
                    "metrics_json": json.dumps(result["metrics"], ensure_ascii=False, sort_keys=True),
                    "frequency_summary": result.get("frequency", ""),
                    "evidence": result["evidence"],
                    "error": "",
                }
            )
        except Exception as exc:
            rows.append({**base, "status": "Failed", "metrics_json": "{}", "frequency_summary": "", "evidence": "", "error": str(exc)})
    return rows


def write_csv(path: Path, rows: List[Dict[str, Any]], fields: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def scenario_glossary_rows() -> List[Dict[str, Any]]:
    return [
        {
            "dataset_id": spec.dataset_id,
            "data_type": spec.data_type,
            "scenario_group": spec.scenario_group,
            "scenarios": "; ".join(spec.scenarios),
            "source_name": spec.source_name,
            "scenario_meaning": SCENARIO_MEANINGS.get(spec.dataset_id, ""),
            "pass_example": SCENARIO_EXAMPLES.get(spec.dataset_id, {}).get("good", ""),
            "violation_example": SCENARIO_EXAMPLES.get(spec.dataset_id, {}).get("violation", ""),
        }
        for spec in DATASETS
    ]


def detailed_scenario_markdown_lines() -> List[str]:
    lines = [
        "# Diễn Giải Chi Tiết Các Kịch Bản Data Quality",
        "",
        "Tài liệu này diễn giải từng kịch bản theo hướng dùng để báo cáo và thảo luận thiết kế. Các ví dụ `Violation` là ví dụ minh họa failure mode cần phát hiện, không phải dữ liệu synthetic được đưa vào sample raw.",
        "",
    ]
    for spec in DATASETS:
        block = SCENARIO_DETAIL_BLOCKS.get(spec.dataset_id)
        if block:
            lines.extend([block, ""])
    return lines


def write_tree() -> None:
    by_type: Dict[str, Dict[str, List[DatasetSpec]]] = {}
    for spec in DATASETS:
        by_type.setdefault(spec.data_type, {}).setdefault(spec.scenario_group, []).append(spec)
    mermaid_lines = ["mindmap", "  root((Raw data taxonomy))"]
    for data_type, groups in by_type.items():
        mermaid_lines.append(f"    {data_type}")
        for group, specs in groups.items():
            mermaid_lines.append(f"      {group}")
            for spec in specs:
                scenario = " / ".join(spec.scenarios)
                mermaid_lines.append(f"        {scenario}")
                mermaid_lines.append(f"          {spec.source_name}")
    lines = ["# Cây Taxonomy Raw Data", "", "Cây này đi từ `data type` -> `DQ scenario` -> `dataset candidate`. Các technical terms được giữ bằng tiếng Anh để khớp với code và CSV reports.", "", "File `raw_data_taxonomy_tree.mmd` là Mermaid code thuần, có thể copy trực tiếp vào Mermaid Live Editor.", "", "```mermaid", *mermaid_lines, "```", ""]
    (REPORTS_DIR / "raw_data_taxonomy_tree.md").write_text("\n".join(lines), encoding="utf-8")
    (REPORTS_DIR / "raw_data_taxonomy_tree.mmd").write_text("\n".join(mermaid_lines) + "\n", encoding="utf-8")


def write_detailed_scenario_report() -> None:
    (REPORTS_DIR / "scenario_explanation_detailed.md").write_text(
        "\n".join(detailed_scenario_markdown_lines()).rstrip() + "\n",
        encoding="utf-8",
    )


def status_counts(rows: List[Dict[str, Any]], key: str) -> Dict[str, Counter]:
    output: Dict[str, Counter] = {}
    for row in rows:
        output.setdefault(row[key], Counter())[row["status"]] += 1
    return output


def report_note_vi(text: str) -> str:
    replacements = {
        "local existing file; source identity must be documented externally": "file local đã tồn tại; danh tính source gốc cần được ghi nhận riêng",
        "transport=http; allowed only because this official source lacks a stable HTTPS path in this probe": "transport=http; chỉ cho phép vì source official này chưa có HTTPS ổn định trong probe hiện tại",
        "non-empty structured sample; no executable magic, dangerous suffix, archive traversal, or corrupt archive member detected": "sample structured không rỗng; không phát hiện executable magic, suffix nguy hiểm, archive traversal, hoặc archive member hỏng",
        "source trust check failed": "source trust check failed",
        "allowlisted_host": "allowlisted_host",
        "transport=https": "transport=https",
    }
    output = text
    for old, new in replacements.items():
        output = output.replace(old, new)
    return output


def write_report(matrix_rows: List[Dict[str, Any]], verification_rows: List[Dict[str, Any]]) -> None:
    matrix_by_id = {row["dataset_id"]: row for row in matrix_rows}
    by_type = status_counts(verification_rows, "data_type")
    lines = [
        "# Báo Cáo Taxonomy Probe",
        "",
        "Báo cáo này được sinh từ `prep_data.md` và các local probe samples. Nguyên tắc là chỉ dùng raw public/official samples, không mutation, không synthetic corruption, và không claim coverage nếu không có measured evidence.",
        "",
        "Security note: probe này giúp giảm rủi ro nhưng không thể chứng minh tuyệt đối rằng public file là vô hại. Pipeline chỉ tải từ allowlisted public/official/credible hosts, reject unknown hosts và unsafe redirects, giữ sample nhỏ, không execute downloaded files, và scan output để tìm dangerous suffixes, executable magic, corrupt archives, archive path traversal trước khi verification.",
        "",
        "## Tóm Tắt Coverage Theo Data Type",
        "",
        "| Data type | Verified | Partial | Not covered | Failed | Dataset leaves |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for data_type in sorted(by_type):
        counts = by_type[data_type]
        total = sum(counts.values())
        lines.append(
            f"| {data_type} | {counts.get('Verified', 0)} | {counts.get('Partial', 0)} | {counts.get('Not covered', 0)} | {counts.get('Failed', 0)} | {total} |"
        )

    lines.extend(
        [
            "",
            "## Giải Thích Scenario",
            "",
            "Phần này giải thích ý nghĩa của từng kịch bản DQ trong cây `data type -> scenario -> dataset`. Mỗi dòng có thêm ví dụ `Pass` và `Violation` để khi báo cáo có thể nói rõ hệ thống cần phát hiện điều gì. Các ví dụ này là mô tả kỳ vọng kiểm tra, không phải dữ liệu synthetic được thêm vào sample.",
            "",
            "| Data type | Scenario group | Scenario | Ý nghĩa | Ví dụ Pass | Ví dụ Violation |",
            "|---|---|---|---|---|---|",
        ]
    )
    for spec in DATASETS:
        meaning = SCENARIO_MEANINGS.get(spec.dataset_id, "").replace("|", "\\|")
        pass_example = SCENARIO_EXAMPLES.get(spec.dataset_id, {}).get("good", "").replace("|", "\\|")
        violation_example = SCENARIO_EXAMPLES.get(spec.dataset_id, {}).get("violation", "").replace("|", "\\|")
        lines.append(f"| {spec.data_type} | {spec.scenario_group} | {'; '.join(spec.scenarios)} | {meaning} | {pass_example} | {violation_example} |")

    lines.extend(
        [
            "",
            "## Diễn Giải Chi Tiết Kịch Bản",
            "",
            "Phần này viết chi tiết hơn theo từng scenario để có thể dùng khi trình bày với nhóm trưởng. Bản tách riêng cũng được sinh tại `reports/scenario_explanation_detailed.md`.",
            "",
        ]
    )
    lines.extend(detailed_scenario_markdown_lines()[4:])

    lines.extend(
        [
            "",
            "## Kiểm Tra Source Và File Safety",
            "",
            "Bảng này ghi lại source có nằm trong allowlist không, transport có an toàn không, file tải xuống có pass safety scan không, và SHA-256 để truy vết lại sample.",
            "",
            "| Dataset | Source status | Download safety | Ghi chú | SHA-256 |",
            "|---|---|---|---|---|",
        ]
    )
    for row in matrix_rows:
        source_notes = report_note_vi(row.get("source_security_notes") or "").replace("|", "\\|")
        download_notes = report_note_vi(row.get("download_safety_notes") or row.get("download_error") or "").replace("|", "\\|")
        sha = row.get("sha256", "")
        sha_short = sha[:160] + "..." if len(sha) > 160 else sha
        notes = "; ".join(part for part in [source_notes, download_notes] if part)
        lines.append(
            f"| {row['source_name']} | {row.get('source_security_status', '')} | {row.get('download_safety_status', '') or row.get('download_status', '')} | {notes} | `{sha_short}` |"
        )

    lines.extend(
        [
            "",
            "## Evidence Chi Tiết Theo Scenario",
            "",
            "Mỗi dòng dưới đây là một claim coverage. Cột `Frequency in sample` cho biết hiện tượng/kịch bản xuất hiện bao nhiêu lần hoặc chiếm bao nhiêu phần trăm trong raw sample.",
            "",
            "| Data type | Scenario group | Dataset | Status | Ý nghĩa | Ví dụ Violation cần bắt | Frequency in sample | Evidence |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for row in verification_rows:
        meaning = (row.get("scenario_meaning") or "").replace("|", "\\|")
        violation_example = (row.get("violation_example") or "").replace("|", "\\|")
        frequency = (row.get("frequency_summary") or "").replace("|", "\\|")
        evidence = row["evidence"].replace("|", "\\|") if row["evidence"] else report_note_vi(row["error"]).replace("|", "\\|")
        lines.append(f"| {row['data_type']} | {row['scenario_group']} | {row['source_name']} | {row['status']} | {meaning} | {violation_example} | {frequency} | {evidence} |")

    gaps = [
        ("CSV", "Corrupt/partial CSV download", "Chưa covered nếu không có official corrupt file; vòng này không mutate data để tự tạo lỗi."),
        ("JSON / JSONL", "Transport truncation / partial final line", "Chưa covered nếu raw source không có hiện tượng này; JSONTestSuite chỉ cover syntax invalidity."),
        ("XML", "Malformed XML from truncation", "Chưa covered; StackExchange/arXiv được xử lý như raw official XML, không tự cắt hỏng."),
        ("XLSX", "Formulas / merged cells / hidden sheets", "Chưa covered nếu World Bank/UCI raw workbook không có những đặc điểm này trong sample."),
        ("Compressed archives", "Intentionally corrupt archive", "Chưa covered; official archives được kỳ vọng pass integrity check, không tự corrupt file."),
        ("Fixed-width", "Mainframe trailer/control totals", "Chưa covered trong NOAA sample hiện tại."),
    ]
    lines.extend(["", "## Coverage Gaps", "", "Các gap dưới đây là những kịch bản chưa có evidence thật từ raw public samples. Chúng được ghi là gap thay vì tạo dữ liệu giả để ép coverage.", "", "| Data type | Gap | Lý do |", "|---|---|---|"])
    for data_type, gap, reason in gaps:
        lines.append(f"| {data_type} | {gap} | {reason} |")

    lines.extend(["", "## Khuyến Nghị Giữ Dataset", "", "| Dataset | Status | Local sample | Recommendation |", "|---|---|---|---|"])
    for row in verification_rows:
        matrix = matrix_by_id.get(row["dataset_id"], {})
        recommendation = "Keep - có measured evidence" if row["status"] == "Verified" else "Review - cần kiểm tra thêm"
        if row["status"] == "Failed":
            recommendation = "Fix source hoặc skip"
        lines.append(f"| {row['source_name']} | {row['status']} | `{row['sample_path']}` | {recommendation} |")

    (REPORTS_DIR / "taxonomy_probe_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    matrix_rows, infos = run_downloads()
    verification_rows = run_verification(infos)
    write_tree()
    write_detailed_scenario_report()
    write_csv(
        REPORTS_DIR / "taxonomy_dataset_matrix.csv",
        matrix_rows,
        [
            "dataset_id",
            "data_type",
            "scenario_group",
            "scenarios",
            "source_name",
            "source_url",
            "credibility",
            "expected_evidence",
            "source_security_status",
            "source_security_notes",
            "local_sample",
            "download_status",
            "download_error",
            "download_safety_status",
            "download_safety_notes",
            "sha256",
            "size_bytes",
        ],
    )
    write_csv(
        REPORTS_DIR / "source_security_audit.csv",
        matrix_rows,
        [
            "dataset_id",
            "source_name",
            "source_url",
            "source_security_status",
            "source_security_notes",
            "local_sample",
            "download_status",
            "download_error",
            "download_safety_status",
            "download_safety_notes",
            "sha256",
            "size_bytes",
        ],
    )
    write_csv(
        REPORTS_DIR / "scenario_glossary.csv",
        scenario_glossary_rows(),
        [
            "dataset_id",
            "data_type",
            "scenario_group",
            "scenarios",
            "source_name",
            "scenario_meaning",
            "pass_example",
            "violation_example",
        ],
    )
    write_csv(
        REPORTS_DIR / "scenario_verification.csv",
        verification_rows,
        [
            "dataset_id",
            "data_type",
            "scenario_group",
            "scenarios",
            "scenario_meaning",
            "pass_example",
            "violation_example",
            "source_name",
            "sample_path",
            "status",
            "frequency_summary",
            "metrics_json",
            "evidence",
            "error",
        ],
    )
    write_report(matrix_rows, verification_rows)
    log("wrote taxonomy reports")


if __name__ == "__main__":
    main()
