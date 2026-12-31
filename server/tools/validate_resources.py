from __future__ import annotations

import argparse
import sys
from pathlib import Path

SERVER_ROOT = Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from app.resources.validator import validate_resources


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Validate FloriServer static resource tables and icon assets.")
    parser.add_argument("--tables", type=Path, default=None, help="Path to Tables directory.")
    parser.add_argument("--resources", type=Path, default=None, help="Path to resource tables directory (defaults to Tables).")
    parser.add_argument("--icons", type=Path, default=None, help="Path to icons directory (defaults to Tables/icons).")
    args = parser.parse_args()

    res_dir = args.resources or args.tables
    if args.icons is not None:
        icons_dirs = [args.icons]
    elif args.tables is not None and (args.tables / "icons").is_dir():
        icons_dirs = [args.tables / "icons"]
    else:
        icons_dirs = None
    report = validate_resources(res_dir, icons_dirs=icons_dirs)
    print("Resource summary:", report.counts)
    if report.warnings:
        print(f"Warnings ({len(report.warnings)}):")
        for w in report.warnings:
            print(f"  [WARN] {w}")
    if report.errors:
        print(f"Errors ({len(report.errors)}):")
        for e in report.errors:
            print(f"  [ERR]  {e}")
        raise SystemExit(1)
    print("All resource tables validated successfully (0 errors).")


if __name__ == "__main__":
    main()
