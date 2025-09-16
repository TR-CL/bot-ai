import json
import logging
import os
import threading
from typing import Any, Dict

from app.config import settings

log = logging.getLogger("app.prompts")

_DEFAULT_SYSTEM = "Eres TuRepuestero. Si hay OEM, búscalo directo. Si no hay VIN ni OEM, pide marca, modelo, año, motor y pieza."


class PromptLoader:
    """Carga perezosa y con autoreload (por mtime) de prompts JSON."""

    def __init__(self, path: str):
        self.path = path
        self._mtime: float | None = None
        self._cache: Dict[str, Any] = {}
        self._lock = threading.Lock()

    def _load_from_disk(self) -> Dict[str, Any]:
        with open(self.path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _maybe_reload(self) -> None:
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            if self._mtime is None:
                log.warning("prompts file missing: %s (using defaults)", self.path)
            return
        if self._mtime != st.st_mtime:
            try:
                data = self._load_from_disk()
                with self._lock:
                    self._cache = data
                    self._mtime = st.st_mtime
                log.info("prompts loaded: %s (mtime=%s)", self.path, self._mtime)
            except Exception:
                log.exception("failed to load prompts from %s", self.path)

    def get(self, key: str, default: Any = None) -> Any:
        self._maybe_reload()
        with self._lock:
            return self._cache.get(key, default)


_loader = PromptLoader(settings.prompts_path)


def get_system_prompt() -> str:
    return _loader.get("system_prompt", _DEFAULT_SYSTEM)
