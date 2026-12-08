"""轻量卡顿探测：UI 心跳停止 >0.8s 时把当时各线程栈写进 perf.log。"""
from __future__ import annotations

import faulthandler
import os
import threading
import time
from pathlib import Path


class StallWatch:
    def __init__(self, log_dir: Path, page_getter=None) -> None:
        self.log = log_dir / "perf.log"
        self.page_getter = page_getter
        self._beat = time.monotonic()
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="stall-watch", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def beat(self) -> None:
        self._beat = time.monotonic()

    def stop(self) -> None:
        self._stop = True

    def _run(self) -> None:
        while not self._stop:
            time.sleep(0.1)
            gap = time.monotonic() - self._beat
            if gap < 0.8:
                continue
            try:
                self.log.parent.mkdir(parents=True, exist_ok=True)
                if self.log.exists() and self.log.stat().st_size > 1_500_000:
                    self.log.unlink()
                with self.log.open("a", encoding="utf-8") as f:
                    page = ""
                    try:
                        page = self.page_getter() if self.page_getter else ""
                    except Exception:  # noqa: BLE001
                        pass
                    f.write(f"\n=== stall {gap:.2f}s at {time.strftime('%H:%M:%S')} page={page} ===\n")
                    f.flush()
                    faulthandler.dump_traceback(file=f, all_threads=True)
            except Exception:  # noqa: BLE001
                pass
            self._beat = time.monotonic()
