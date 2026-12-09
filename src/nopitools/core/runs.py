"""Records finished runs, so they can be listed later.

Each successful run gets a `meta.json` in its output folder. Runs without one
(failed or interrupted) are not listed."""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

META = "meta.json"
log = logging.getLogger("nopitools")


def save_meta(run_dir: Path, data: dict) -> None:
    meta = {"run_id": run_dir.name, "created_at": datetime.now(UTC).isoformat(), **data}
    (run_dir / META).write_text(json.dumps(meta, indent=2))


def list_runs(feature_dir: Path, limit: int) -> list[dict]:
    """Finished runs in `feature_dir`, newest first."""
    runs = []
    for meta_file in feature_dir.glob(f"*/{META}"):
        try:
            runs.append(json.loads(meta_file.read_text()))
        except (OSError, ValueError) as e:
            log.warning("Skipping unreadable %s: %r", meta_file, e)
    runs.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return runs[:limit]
