"""Command line entry point: ``python -m dtu02405 import|serve|check|classify|stats``."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import offline
from .config import Settings
from .db import connect
from .ingest.importer import import_paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dtu02405", description="Offline DTU 02405 study library")
    parser.add_argument("--data-dir", type=Path, help="data directory (default: per-user app data)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="import files or folders")
    imp.add_argument("paths", nargs="+", type=Path)
    srv = sub.add_parser("serve", help="run the local API for the desktop UI")
    srv.add_argument("--port", type=int, default=8765)
    sub.add_parser("check", help="run the offline self-check and print it as JSON")
    sub.add_parser("index", help="build or update the search index (semantic vectors + math terms)")
    mdl = sub.add_parser("model", help="install the embedding model for semantic search (setup time only)")
    mdl.add_argument("action", choices=["status", "fetch", "import"])
    mdl.add_argument("source", nargs="?", type=Path, help="for import: folder holding model.onnx + tokenizer.json")
    sub.add_parser("classify", help="run the rule classifier over all questions and print the report as JSON")
    st = sub.add_parser("stats", help="print topic counts per exam year (descriptive only)")
    st.add_argument("--level", choices=["section", "chapter"], default="section")
    st.add_argument("--csv", type=Path, help="also write the table to this CSV file")
    st.add_argument("--exclude-review", action="store_true", help="leave out questions flagged for review")
    args = parser.parse_args(argv)

    settings = Settings.load(args.data_dir)
    if args.cmd == "model":
        from .search.cli import model_command

        return model_command(settings, args.action, args.source)
    offline.install()

    if args.cmd == "index":
        from .search.cli import index_command

        return index_command(settings)

    if args.cmd == "import":
        report = import_paths(connect(settings.db_path), settings, args.paths)
        for f in report.files:
            if f.status != "duplicate":
                extra = f" questions={f.questions}" if f.questions else ""
                extra += f" answers={f.answers}" if f.answers else ""
                print(f"{f.status:11} {f.filename}{extra}")
                for issue in f.issues:
                    print(f"            ! {issue}")
        for d in report.disagreements:
            print(f"DISAGREEMENT {d}")
        print(f"imported={report.count('imported')} duplicates={report.count('duplicate')} "
              f"unsupported={report.count('unsupported')} failed={report.count('failed')}")
        from .classify.store import classify_all

        run = classify_all(connect(settings.db_path))
        print(f"classified={run.classified} needs_review={run.needs_review} unmatched={run.unmatched} "
              f"(manual labels kept: {run.skipped_manual})")

        from .search.cli import index_command

        return index_command(settings)

    if args.cmd == "classify":
        from .classify.store import classify_all

        conn = connect(settings.db_path)
        try:
            print(json.dumps(classify_all(conn).to_dict(), indent=2, ensure_ascii=False))
        finally:
            conn.close()
        return 0

    if args.cmd == "stats":
        return _stats(settings, args)

    from .api.app import create_app

    app = create_app(settings)
    if args.cmd == "check":
        from fastapi.testclient import TestClient

        result = TestClient(app).get("/self-check").json()
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def _stats(settings: Settings, args: argparse.Namespace) -> int:
    import csv

    from .classify.stats import stats_table, topic_frequency

    conn = connect(settings.db_path)
    try:
        data = topic_frequency(conn, level=args.level, include_review=not args.exclude_review)
    finally:
        conn.close()
    header, rows = stats_table(data)
    cells = [[str(c) if c is not None else "" for c in row] for row in [header, *rows]]
    widths = [max(len(r[i]) for r in cells) for i in range(len(header))]
    widths[1] = min(widths[1], 40)
    for n, row in enumerate(cells):
        print("  ".join(c[:widths[i]].ljust(widths[i]) if i < 2 else c.rjust(widths[i]) for i, c in enumerate(row)))
        if n == 0 or n == len(cells) - 4:
            print("  ".join("-" * w for w in widths))
    print(data["note"])
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([header, *rows])
        print(f"wrote {args.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
