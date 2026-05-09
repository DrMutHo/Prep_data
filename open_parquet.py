#!/usr/bin/env python3
import argparse
from pathlib import Path
import sys


DEFAULT_FILE = "yellow_tripdata_2026-01.parquet"
EXCEL_MAX_ROWS = 1_048_576
EXCEL_MAX_DATA_ROWS = EXCEL_MAX_ROWS - 1


def load_dependencies():
    try:
        import pandas as pd
        import pyarrow.parquet as pq
    except ModuleNotFoundError as exc:
        missing = exc.name
        print(
            f"Thieu thu vien '{missing}'. Hay cai dat bang lenh:\n"
            "  python3 -m pip install -r requirements.txt\n",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    return pd, pq


def export_csv_in_batches(parquet_file, output_path, batch_size, max_rows=None):
    rows_written = 0

    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        for batch in parquet_file.iter_batches(batch_size=batch_size):
            if max_rows is not None:
                remaining_rows = max_rows - rows_written
                if remaining_rows <= 0:
                    break
                if batch.num_rows > remaining_rows:
                    batch = batch.slice(0, remaining_rows)

            df = batch.to_pandas()
            df.to_csv(csv_file, index=False, header=(rows_written == 0))
            rows_written += len(df)
            print(f"Da ghi {rows_written:,} dong...", end="\r", flush=True)

    print(f"\nDa xuat CSV: {output_path} ({rows_written:,} dong)")


def main():
    parser = argparse.ArgumentParser(description="Mo va xem nhanh file Parquet.")
    parser.add_argument(
        "path",
        nargs="?",
        default=DEFAULT_FILE,
        help=f"Duong dan file Parquet, mac dinh: {DEFAULT_FILE}",
    )
    parser.add_argument(
        "--rows",
        type=int,
        default=10,
        help="So dong dau tien can hien thi, mac dinh: 10",
    )
    parser.add_argument(
        "--to-csv",
        metavar="OUTPUT.csv",
        help="Neu can, xuat toan bo du lieu ra file CSV",
    )
    parser.add_argument(
        "--csv-rows",
        type=int,
        help="Chi xuat N dong dau tien ra CSV, phu hop khi mo bang Excel",
    )
    parser.add_argument(
        "--csv-batch-size",
        type=int,
        default=100_000,
        help="So dong ghi moi lan khi xuat CSV, mac dinh: 100000",
    )
    args = parser.parse_args()

    parquet_path = Path(args.path)
    if not parquet_path.exists():
        print(f"Khong tim thay file: {parquet_path}", file=sys.stderr)
        raise SystemExit(1)

    pd, pq = load_dependencies()

    parquet_file = pq.ParquetFile(parquet_path)
    print(f"File: {parquet_path}")
    print(f"So dong: {parquet_file.metadata.num_rows:,}")
    print(f"So cot: {parquet_file.metadata.num_columns:,}")
    print("\nSchema:")
    print(parquet_file.schema)

    preview_table = parquet_file.read_row_group(0).slice(0, args.rows)
    df = preview_table.to_pandas()

    print(f"\n{args.rows} dong dau tien:")
    print(df.head(args.rows).to_string(index=False))

    print("\nKieu du lieu:")
    print(df.dtypes)

    if args.to_csv:
        output_path = Path(args.to_csv)
        if args.csv_rows is None and parquet_file.metadata.num_rows > EXCEL_MAX_ROWS:
            print(
                "\nLuu y: Excel chi mo duoc toi da "
                f"{EXCEL_MAX_ROWS:,} dong moi sheet tinh ca header. File nay co "
                f"{parquet_file.metadata.num_rows:,} dong."
            )
            print(
                "Neu chi can mo bang Excel, nen chay: "
                f"{sys.argv[0]} --to-csv {output_path} --csv-rows {EXCEL_MAX_DATA_ROWS}"
            )

        export_csv_in_batches(
            parquet_file,
            output_path,
            batch_size=args.csv_batch_size,
            max_rows=args.csv_rows,
        )


if __name__ == "__main__":
    main()
