"""Verify, optionally download, and preprocess the Goodbooks-10k dataset.

Usage (from repository root):
    python -m engine.preprocessing.fetch_dataset              # Check status only
    python -m engine.preprocessing.fetch_dataset --download   # Download missing/invalid files
    python -m engine.preprocessing.fetch_dataset --preprocess # Validate and run clean_data.py
    python -m engine.preprocessing.fetch_dataset --download --preprocess

Manual placement:
    Download the five CSV files from https://github.com/zygmuntz/goodbooks-10k
    and place them inside `data/raw/`:
      - books.csv
      - ratings.csv
      - tags.csv
      - book_tags.csv
      - to_read.csv

Large CSV files are ignored by `.gitignore` and should never be committed.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

BASE_URL = "https://raw.githubusercontent.com/zygmuntz/goodbooks-10k/master"

# Required columns verified against each raw CSV header.
DATASET_SPEC: Dict[str, List[str]] = {
    "books.csv": [
        "book_id",
        "goodreads_book_id",
        "authors",
        "title",
        "average_rating",
    ],
    "ratings.csv": ["user_id", "book_id", "rating"],
    "tags.csv": ["tag_id", "tag_name"],
    "book_tags.csv": ["goodreads_book_id", "tag_id", "count"],
    "to_read.csv": ["user_id", "book_id"],
}

# Minimum byte sizes to catch empty or stub files immediately.
MIN_SIZE_BYTES: Dict[str, int] = {
    "books.csv": 100_000,
    "ratings.csv": 1_000_000,
    "tags.csv": 50_000,
    "book_tags.csv": 1_000_000,
    "to_read.csv": 500_000,
}

# Note: In Goodbooks-10k, ratings.csv is split across GitHub or hosted in full at master.
DOWNLOAD_URLS: Dict[str, str] = {
    filename: f"{BASE_URL}/{filename}" for filename in DATASET_SPEC
}


def validate_csv(path: Path, required_columns: List[str], min_bytes: int) -> Tuple[bool, str]:
    """Validate that a CSV exists, meets minimum size, and contains required columns."""
    if not path.exists():
        return False, "missing"

    size = path.stat().st_size
    if size < min_bytes:
        return False, f"too small ({size:,} bytes; expected >= {min_bytes:,} bytes)"

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            first_row = next(reader, None)
    except OSError as exc:
        return False, f"unreadable ({exc})"
    except UnicodeDecodeError as exc:
        return False, f"encoding error ({exc})"

    if not header:
        return False, "empty header"

    header_set = {col.strip() for col in header}
    missing_cols = [col for col in required_columns if col not in header_set]
    if missing_cols:
        return False, f"missing columns: {', '.join(missing_cols)}"

    if first_row is None:
        return False, "no data rows"

    return True, f"valid ({size / (1024 * 1024):.2f} MB)"


def check_all_files() -> Dict[str, Tuple[bool, str]]:
    """Check all five required Goodbooks-10k files in data/raw/."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    results: Dict[str, Tuple[bool, str]] = {}
    for filename, required_columns in DATASET_SPEC.items():
        path = RAW_DIR / filename
        results[filename] = validate_csv(path, required_columns, MIN_SIZE_BYTES[filename])
    return results


def download_file(filename: str, url: str, dest: Path, max_attempts: int = 3) -> Tuple[bool, str]:
    """Download a single CSV file to a temporary path with retries before replacing dest."""
    tmp_path = dest.with_suffix(".csv.part")
    last_error = "unknown error"
    for attempt in range(1, max_attempts + 1):
        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "Shelfwise-Dataset-Setup/1.0"},
            )
            with urllib.request.urlopen(request, timeout=180) as response, tmp_path.open("wb") as out:
                if response.status != 200:
                    last_error = f"HTTP {response.status}"
                    continue
                shutil.copyfileobj(response, out)

            ok, detail = validate_csv(tmp_path, DATASET_SPEC[filename], MIN_SIZE_BYTES[filename])
            if not ok:
                tmp_path.unlink(missing_ok=True)
                last_error = f"downloaded file failed validation ({detail})"
                continue

            tmp_path.replace(dest)
            return True, detail
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            tmp_path.unlink(missing_ok=True)
            last_error = str(exc)
            if attempt < max_attempts:
                wait_seconds = attempt * 2
                print(f"    -> attempt {attempt} failed ({last_error}), retrying in {wait_seconds}s...")
                time.sleep(wait_seconds)
    return False, last_error


def print_status(results: Dict[str, Tuple[bool, str]]) -> None:
    """Pretty-print dataset validation status."""
    print(f"\nGoodbooks-10k status in {RAW_DIR}:")
    print("-" * 64)
    for filename, (ok, detail) in results.items():
        badge = "OK  " if ok else "FAIL"
        print(f"  [{badge}] {filename:<15} — {detail}")
    print("-" * 64)


def print_manual_instructions(invalid_files: List[str]) -> None:
    """Print clear manual download instructions."""
    print("\nManual setup required for:")
    for filename in invalid_files:
        print(f"  - {filename}")
    print(
        "\nDownload the Goodbooks-10k CSV files from:\n"
        "  https://github.com/zygmuntz/goodbooks-10k\n"
        f"\nPlace them directly inside:\n  {RAW_DIR}\n"
        "\nNote: If `ratings.csv` is not directly downloadable from GitHub raw,\n"
        "grab the full dataset release or archive (e.g., Kaggle goodbooks-10k)\n"
        "and ensure all 5 CSV files are placed in `data/raw/`."
    )


def run_preprocessing() -> None:
    """Invoke the existing preprocessing pipeline without altering it."""
    from engine.preprocessing import clean_data

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    clean_data.main()


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify, download, and preprocess the Goodbooks-10k dataset."
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download missing or invalid CSV files into data/raw/.",
    )
    parser.add_argument(
        "--preprocess",
        action="store_true",
        help="Run engine/preprocessing/clean_data.py after verifying all 5 files.",
    )
    args = parser.parse_args(argv)

    results = check_all_files()
    print_status(results)

    invalid = [name for name, (ok, _) in results.items() if not ok]

    if args.download and invalid:
        print("\nAttempting to download missing/invalid files...")
        for filename in invalid:
            url = DOWNLOAD_URLS[filename]
            print(f"  Downloading {filename} from {url} ...")
            ok, detail = download_file(filename, url, RAW_DIR / filename)
            if ok:
                print(f"    -> saved ({detail})")
            else:
                print(f"    -> failed ({detail})")
        results = check_all_files()
        print_status(results)
        invalid = [name for name, (ok, _) in results.items() if not ok]

    if invalid:
        print_manual_instructions(invalid)
        return 1

    print("\nAll five Goodbooks-10k CSV files are present and valid.")

    if args.preprocess:
        print("\nRunning preprocessing pipeline (clean_data.py)...")
        run_preprocessing()

    return 0


if __name__ == "__main__":
    sys.exit(main())
