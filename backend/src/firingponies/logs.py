"""One JSON object per line, so logs can be searched by field. Keys in request addresses are blanked out."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from .providers.http import redact

_PLAIN = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        out = {
            "at": datetime.fromtimestamp(r.created, UTC).isoformat(timespec="milliseconds"),
            "level": r.levelname.lower(),
            "from": r.name,
            "message": r.getMessage(),
            **{k: v for k, v in vars(r).items() if k not in _PLAIN},
        }
        if r.exc_info:
            out["error"] = self.formatException(r.exc_info)
        out = {k: redact(v) if isinstance(v, str) else v for k, v in out.items()}
        return json.dumps(out, default=str, ensure_ascii=False)


def setup(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # Routine messages from these say nothing the job line does not.
    for name in ("apscheduler", "httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
