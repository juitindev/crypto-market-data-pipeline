"""
=============================================================================
Module: ingestion/recorder.py
JSONL tick recorder. Append-only with size-based rotation.

Files land under ``logs/`` by default (override via env var
MARKET_PIPELINE_LOG_DIR or constructor arg).
=============================================================================
"""
import json
import logging
import os
import time
from datetime import datetime

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB

DEFAULT_LOG_DIR = os.environ.get("MARKET_PIPELINE_LOG_DIR", "logs")


class TickRecorder:
    """JSONL tick recorder with size-based file rotation."""

    def __init__(
        self,
        market_data_dir: str | None = None,
    ):
        self.market_data_dir = market_data_dir or os.path.join(
            DEFAULT_LOG_DIR, "market_ticks"
        )
        os.makedirs(self.market_data_dir, exist_ok=True)
        logger.info(f"TickRecorder initialized | dir={self.market_data_dir}")

    def _safe_append(self, filepath: str, record: dict):
        """Append one record as a JSON line. Rotates the file if it exceeds the size cap."""
        try:
            if os.path.exists(filepath) and os.path.getsize(filepath) > MAX_FILE_SIZE:
                rotated = filepath + f".{int(time.time())}.bak"
                os.rename(filepath, rotated)
                logger.info(f"log rotated: {filepath} -> {rotated}")

            with open(filepath, 'a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        except Exception as e:
            logger.error(f"file write failed [{filepath}]: {e}")

    async def record_tick(self, symbol: str, payload: dict):
        """Persist one market-data tick. Caller decides what fields to include."""
        date_str = datetime.now().strftime("%Y-%m-%d")
        safe_sym = symbol.replace("/", "_")
        filepath = os.path.join(
            self.market_data_dir, f"tick_{safe_sym}_{date_str}.jsonl"
        )
        record = {"ts": time.time(), "symbol": symbol, **payload}
        self._safe_append(filepath, record)
