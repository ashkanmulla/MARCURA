"""
Rule cache: stores structured rule schemas extracted by the LLM.
Prevents redundant LLM calls for the same rule; supports invalidation.
"""
from __future__ import annotations

import json
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from loguru import logger


class RuleCache:
    """
    Lightweight file-backed cache of extracted rule schemas.
    Key: rule_name (e.g. "Light Dues")
    Value: RuleEntry dict with parsed_schema, confidence, timestamps, citations
    """

    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_file = self.cache_dir / "rule_cache.json"
        self._data: Dict[str, dict] = {}
        self._load()

    # -------------------------------------------------------
    def get(self, rule_name: str) -> Optional[dict]:
        """Return cached rule entry or None."""
        return self._data.get(self._key(rule_name))

    def set(
        self,
        rule_name: str,
        raw_text: str,
        parsed_schema: dict,
        page_numbers: List[int],
        confidence: float,
        citations: List[dict],
    ) -> None:
        """Store/update a rule entry."""
        key = self._key(rule_name)
        self._data[key] = {
            "rule_id": key,
            "name": rule_name,
            "raw_text": raw_text,
            "page_numbers": page_numbers,
            "parsed_schema": parsed_schema,
            "confidence": confidence,
            "citations": citations,
            "last_updated": datetime.utcnow().isoformat(),
        }
        self._save()
        logger.debug(f"Cached rule: {rule_name} (conf={confidence:.2f})")

    def invalidate(self, rule_name: str) -> None:
        key = self._key(rule_name)
        if key in self._data:
            del self._data[key]
            self._save()

    def clear(self) -> None:
        self._data = {}
        self._save()

    def list_rules(self) -> List[str]:
        return [v["name"] for v in self._data.values()]

    # -------------------------------------------------------
    def _key(self, rule_name: str) -> str:
        return hashlib.md5(rule_name.lower().strip().encode()).hexdigest()

    def _load(self) -> None:
        if self._cache_file.exists():
            try:
                with open(self._cache_file, "r", encoding="utf-8") as fh:
                    self._data = json.load(fh)
                logger.debug(f"Rule cache loaded: {len(self._data)} entries")
            except Exception as e:
                logger.warning(f"Could not load rule cache: {e}")
                self._data = {}

    def _save(self) -> None:
        with open(self._cache_file, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, indent=2)
