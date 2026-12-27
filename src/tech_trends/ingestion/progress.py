"""Report progress for each stage using only work scheduled in this run."""

import logging
from time import monotonic

logger = logging.getLogger(__name__)


class Progress:
    def __init__(self, stage: str, total: int) -> None:
        self.stage = stage
        self.total = total
        self.started = monotonic()
        logger.info("%s started: total=%d", stage, total)

    def report(self, completed: int) -> None:
        elapsed = monotonic() - self.started
        remaining = self.total - completed
        rate = completed / elapsed if elapsed > 0 else 0
        eta = f"{remaining / rate:.0f}s" if rate else "unknown"
        logger.info(
            "%s: completed=%d total=%d remaining=%d elapsed=%.1fs rate=%.3f/s ETA=%s",
            self.stage,
            completed,
            self.total,
            remaining,
            elapsed,
            rate,
            eta,
        )
