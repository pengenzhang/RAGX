from __future__ import annotations
import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.models.schemas import QALogRecord  # noqa: E402
from app.services.generation.metrics_service import QAMetricsService  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate QA logs for RAGX.")
    parser.add_argument("--limit", type=int, default=0, help="Use only last N logs. 0 means all.")
    parser.add_argument(
        "--logs-path",
        type=str,
        default="",
        help="Path to qa_logs.json. Defaults to METADATA_DIR/qa_logs.json.",
    )
    args = parser.parse_args()

    logs_path = _resolve_logs_path(args.logs_path)
    if not logs_path.exists():
        print(f"qa_logs file not found: {logs_path}")
        return

    data = json.loads(logs_path.read_text(encoding="utf-8"))
    logs = [QALogRecord.model_validate(item) for item in data]
    if args.limit and args.limit > 0:
        logs = logs[-args.limit :]

    metrics = QAMetricsService().build_metrics(logs)
    print(json.dumps(metrics.model_dump(), ensure_ascii=False, indent=2))


def _resolve_logs_path(cli_path: str) -> Path:
    if cli_path:
        return Path(cli_path).resolve()
    metadata_dir = os.getenv("METADATA_DIR", "./data/metadata")
    return (Path(metadata_dir) / "qa_logs.json").resolve()


if __name__ == "__main__":
    main()
