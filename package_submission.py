"""
package_submission.py
---------------------
Assembles the final submission ZIP.

The submission brief requires the archive to contain:

    * the final thesis in PDF format
    * the Turnitin similarity report
    * the presentation file (pptx or pdf)
    * for a public dataset, the source code and the dataset

This script gathers everything except the Turnitin report, which can only be
produced by submitting the thesis PDF to Turnitin. If the report has not yet been
placed in `outputs/`, the script says so explicitly and builds the archive
without it rather than failing silently.

The raw dataset is 45 MB, so it is included only when `--with-dataset` is passed.
Without that flag a short pointer file is written in its place, giving the UCI
download URL and the SHA-256 checksum of the file used in this study.

Usage:
    python package_submission.py
    python package_submission.py --with-dataset
"""

import argparse
import hashlib
import zipfile
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "outputs"

SUBMISSION_NAME = "Benhanan_Theodore_Final_Thesis_Submission"
DATASET_URL = "https://archive.ics.uci.edu/dataset/502/online+retail+ii"

# (source path relative to the project root, path inside the archive, required)
CONTENTS = [
    ("outputs/Final_Thesis.pdf", "01_Final_Thesis.pdf", True),
    ("outputs/Final_Thesis.docx", "Source_Documents/Final_Thesis.docx", False),
    ("outputs/Thesis_Presentation.pptx", "02_Presentation.pptx", True),
    ("outputs/Thesis_Presentation.pdf", "02_Presentation.pdf", False),
    ("outputs/dashboard_static.html", "04_Dashboard/dashboard_static.html", False),
    ("README.md", "README.md", True),
]

# Turnitin report: accepted under any of these names.
TURNITIN_CANDIDATES = [
    "outputs/Turnitin_Report.pdf",
    "outputs/turnitin_report.pdf",
    "outputs/Turnitin.pdf",
]

# Whole directories copied into the archive, with the extensions to include.
DIRECTORIES = [
    ("src", "03_Source_Code", {".py", ".sql"}),
    ("thesis", "03_Source_Code/document_build", {".py"}),
    ("thesis/content", "03_Source_Code/document_build/content", {".txt"}),
    ("figures", "05_Figures", {".png"}),
    ("figures/dashboard", "05_Figures/dashboard", {".png"}),
    ("tables", "06_Tables", {".csv"}),
]


def sha256(path: Path) -> str:
    """Return the SHA-256 checksum of *path*, read in chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_turnitin() -> Path:
    for candidate in TURNITIN_CANDIDATES:
        path = PROJECT_ROOT / candidate
        if path.exists():
            return path
    return None


def build_dataset_pointer(dataset_path: Path) -> str:
    """Text written in place of the dataset when it is not embedded."""
    lines = [
        "DATASET: UCI Online Retail II",
        "=" * 60,
        "",
        "The dataset analysed in this study is publicly available and is not",
        "redistributed in this archive on account of its size (45 MB).",
        "",
        f"Download:  {DATASET_URL}",
        "",
        "Extract 'online_retail_II.xlsx' into the data/ directory, then run the",
        "pipeline as described in README.md.",
        "",
        "The workbook contains two worksheets, 'Year 2009-2010' and",
        "'Year 2010-2011', totalling 1,067,371 records.",
        "",
    ]
    if dataset_path.exists():
        lines += [
            "Verification of the exact file used in this study:",
            f"  filename  online_retail_II.xlsx",
            f"  size      {dataset_path.stat().st_size:,} bytes",
            f"  sha256    {sha256(dataset_path)}",
            "",
        ]
    lines.append(f"Prepared {date.today():%d %B %Y}.")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-dataset", action="store_true",
                        help="embed the 45 MB raw workbook in the archive")
    arguments = parser.parse_args()

    print("=" * 70)
    print("PACKAGING SUBMISSION")
    print("=" * 70)

    archive_path = OUTPUT_DIR / f"{SUBMISSION_NAME}.zip"
    dataset_path = PROJECT_ROOT / "data" / "online_retail_II.xlsx"

    missing_required = []
    warnings = []
    file_count = 0

    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=6) as archive:

        # Individual files.
        for source, target, required in CONTENTS:
            path = PROJECT_ROOT / source
            if path.exists():
                archive.write(path, target)
                file_count += 1
                print(f"  + {target}")
            elif required:
                missing_required.append(source)
                print(f"  ! MISSING (required): {source}")
            else:
                warnings.append(source)

        # Turnitin report.
        turnitin = find_turnitin()
        if turnitin:
            archive.write(turnitin, "07_Turnitin_Report.pdf")
            file_count += 1
            print("  + 07_Turnitin_Report.pdf")
        else:
            missing_required.append("Turnitin report")
            print("  ! MISSING (required): Turnitin report")

        # Directories.
        for source, target, extensions in DIRECTORIES:
            directory = PROJECT_ROOT / source
            if not directory.exists():
                continue
            added = 0
            for item in sorted(directory.iterdir()):
                if item.is_file() and item.suffix.lower() in extensions:
                    archive.write(item, f"{target}/{item.name}")
                    added += 1
            file_count += added
            print(f"  + {target}/  ({added} files)")

        # Cleaned dataset: small enough to always include, and it is what a
        # reader needs in order to rerun the analysis without the two-minute
        # Excel parse.
        cleaned = PROJECT_ROOT / "data" / "processed" / "retail_clean.csv"
        if cleaned.exists():
            archive.write(cleaned, "04_Dataset/retail_clean.csv")
            file_count += 1
            print(f"  + 04_Dataset/retail_clean.csv  "
                  f"({cleaned.stat().st_size / 1_048_576:.1f} MB)")

        segments = PROJECT_ROOT / "data" / "processed" / "customer_rfm_segments.csv"
        if segments.exists():
            archive.write(segments, "04_Dataset/customer_rfm_segments.csv")
            file_count += 1
            print("  + 04_Dataset/customer_rfm_segments.csv")

        # Raw dataset, or a pointer to it.
        if arguments.with_dataset and dataset_path.exists():
            archive.write(dataset_path, "04_Dataset/online_retail_II.xlsx")
            file_count += 1
            print(f"  + 04_Dataset/online_retail_II.xlsx  "
                  f"({dataset_path.stat().st_size / 1_048_576:.1f} MB)")
        else:
            archive.writestr("04_Dataset/DATASET_SOURCE.txt",
                             build_dataset_pointer(dataset_path))
            file_count += 1
            print("  + 04_Dataset/DATASET_SOURCE.txt  (pointer, dataset not embedded)")

    size_mb = archive_path.stat().st_size / 1_048_576
    print(f"\n  Archive: {archive_path.name}  ({size_mb:.1f} MB, {file_count} files)")

    if missing_required:
        print("\n  ITEMS STILL REQUIRED BEFORE SUBMISSION:")
        for item in missing_required:
            print(f"    - {item}")
        if "Turnitin report" in missing_required:
            print("\n    The Turnitin report can only be produced by submitting")
            print("    outputs/Final_Thesis.pdf to Turnitin. Save the resulting")
            print("    report as outputs/Turnitin_Report.pdf and rerun this script.")
    else:
        print("\n  All required items present.")


if __name__ == "__main__":
    main()
