# Cây Taxonomy Raw Data

Cây này đi từ `data type` -> `DQ scenario` -> `dataset candidate`. Các technical terms được giữ bằng tiếng Anh để khớp với code và CSV reports.

File `raw_data_taxonomy_tree.mmd` là Mermaid code thuần, có thể copy trực tiếp vào Mermaid Live Editor.

```mermaid
mindmap
  root((Raw data taxonomy))
    CSV
      Dialect & layout
        delimiter/header/encoding/BOM / comment rows / header absent
          W3C CSVW Test Cases
        quoted field/newline/embedded separator
          csv-spectrum
      Semantics
        mixed types / timestamp fields / large compressed CSV snapshot
          GDELT Event Files
    JSON / JSONL
      Syntax
        malformed JSON / trailing comma / BOM/unicode parser cases
          JSONTestSuite
      Structure
        missing keys / nested arrays / optional objects
          openFDA Drug Event API
        JSONL streaming / event type drift / payload schema variation
          GH Archive
      Transport
        API JSON / array alignment / pipe-delimited index / date validation
          SEC EDGAR data APIs
    XML
      Content
        XML row attributes / escaped markup / embedded HTML text / nullable attributes
          Stack Exchange Data Dump
      Validation
        namespaces / OAI-PMH envelope / schema/prefix handling
          arXiv OAI-PMH
    TXT / log
      Streaming
        gzip text batches / field-count validation / Unicode title handling
          Wikimedia Pageviews
      Layout
        heterogeneous templates / log levels / timestamp extraction / free-text tails
          LogHub Apache
    Parquet
      Schema
        schema/type validation / numeric outliers / month file sample
          NYC TLC Trip Record Data
      Layout
        partitioned directory / remote selective read / nested columns
          Open Targets Disease Parquet
    Avro
      Compatibility
        object container file / writer schema / complex/union/logical fields if present
          Apache Avro test resources
    ORC
      Compatibility
        decimals/timestamps/null placement / stripes/compression/version examples
          Apache ORC examples
    XLSX
      Workbook structure
        workbook sheets / header offset / blank cells / mixed cell types/date serials
          World Bank API Excel download
      Cell semantics
        date parsing / blanks / mixed business rows / duplicates
          UCI Online Retail
    Fixed-width
      Layout
        column offsets / fixed line length / missing sentinels / domain flags
          NOAA GHCN Daily
    Compressed archives
      Integrity
        zip member listing / checksum where available / path traversal/executable check
          GDELT Event ZIP
    Geospatial structured
      GeoJSON family
        FeatureCollection / geometry variants / properties / bbox/detail-style fields
          USGS Earthquake GeoJSON Feed
      OSM family
        node/way/relation / sparse tags / relation depth
          OSM Overpass Hoan Kiem
```
