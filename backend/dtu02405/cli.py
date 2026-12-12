"""Command line entry point: ``python -m dtu02405 import|serve|check|readiness|ocr|bench``."""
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
    rdy = sub.add_parser("readiness", help="pre-exam readiness report; exits non-zero when not ready")
    rdy.add_argument("--full", action="store_true", help="also verify the SHA-256 of every original file")
    rdy.add_argument("--markdown", type=Path, metavar="OUT.md", help="also write the printable Markdown report")
    rdy.add_argument("--json", action="store_true", help="print the report as JSON")
    ocr = sub.add_parser("ocr", help="OCR pages of imported documents that have no text layer")
    ocr.add_argument("--all-missing", action="store_true", help="every document whose text status is not full")
    ocr.add_argument("--doc", type=int, nargs="+", default=[], metavar="ID", help="document ids")
    ocr.add_argument("--force", action="store_true", help="re-OCR pages that were OCR'd before")
    bench = sub.add_parser("bench", help="benchmark import, search latency and retrieval accuracy (read-only)")
    bench.add_argument("--data-dir", dest="bench_data_dir", type=Path, help="library to benchmark")
    bench.add_argument("--import", dest="bench_import", type=Path, help="import this folder into a temp dir first")
    bench.add_argument("--json", dest="bench_json", type=Path, help="also write the results as JSON")
    bench.add_argument("--queries", type=int, default=60, help="queries per query set (default 60)")
    args = parser.parse_args(argv)

    offline.install()
    if args.cmd == "bench":
        from .bench import main as bench_main

        return bench_main(args.bench_data_dir or args.data_dir, args.bench_import, args.bench_json, args.queries)
    settings = Settings.load(args.data_dir)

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
        return 0

    if args.cmd == "readiness":
        from .readiness import render_markdown, render_text, run_readiness

        report = run_readiness(settings, full=args.full)
        print(json.dumps(report, indent=2) if args.json else render_text(report))
        if args.markdown:
            args.markdown.write_text(render_markdown(report), encoding="utf-8")
            print(f"report written to {args.markdown}")
        return 1 if report["status"] == "fail" else 0

    if args.cmd == "ocr":
        from .ocr_cli import run_ocr

        return run_ocr(connect(settings.db_path), settings, args.doc, args.all_missing, args.force)

    from .api.app import create_app

    app = create_app(settings)
    if args.cmd == "check":
        try:
            from fastapi.testclient import TestClient  # needs httpx (dev extra)
        except ImportError:
            from .readiness import run_readiness

            result = run_readiness(settings)
        else:
            result = TestClient(app).get("/self-check").json()
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
