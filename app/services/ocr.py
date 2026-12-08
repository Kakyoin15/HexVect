"""屏幕文字识别（仅识别本地屏幕指定区域的简体中文）。

后端优先级：
  1. winrt  —— Windows 自带 OCR（zh-Hans-CN 语言包），实测 20~50ms/帧，零额外体积，最省性能
  2. rapidocr —— 自带模型，离线可用，精度更高但 CPU 占用大（可选安装，不随安装包分发）
  3. off    —— 关闭识别，仅用客户端接口数据

所有后端都在独立线程里串行执行，主线程只取最新结果；识别频率由性能档位控制。
"""
from __future__ import annotations

import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

CJK = r"\u4e00-\u9fff\u3400-\u4dbf"

_SPACE_BETWEEN_CJK = re.compile(rf"(?<=[{CJK}])\s+(?=[{CJK}])")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")


def normalize_text(s: str) -> str:
    """OCR 原文清洗：CJK 间空格、全角标点、常见误识。"""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("·", ".").replace("•", ".").replace("。", ".").replace("，", ",")
    s = s.replace("％", "%").replace("：", ":：".replace("：", ":"))
    s = _SPACE_BETWEEN_CJK.sub("", s)
    s = _MULTI_SPACE.sub(" ", s)
    return s.strip()


def compact(s: str) -> str:
    """只保留文字与数字，用于模糊比对。"""
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff%.\-+]", "", normalize_text(s))


def prepare_augment_frame(img: np.ndarray) -> np.ndarray:
    """把海克斯名字带处理成「深字浅底」并放大 2 倍，再交给 OCR。

    Windows OCR 在卡面原画/渐变背景上经常把字截断（如「秘术冲拳」只读到
    「术冲拳」）。实测把亮度 90~220 拉满、反色、再放大两倍，三张卡的名字
    能稳定读全，耗时仍只有 30ms 左右，比整块卡面 OCR 更快、更准。
    """
    if img is None or img.size == 0:
        return img
    try:
        b = img[:, :, 0].astype(np.float32)
        g = img[:, :, 1].astype(np.float32)
        r = img[:, :, 2].astype(np.float32)
        lum = 0.114 * b + 0.587 * g + 0.299 * r
        level = np.clip((lum - 90.0) / 130.0, 0.0, 1.0)
        gray = (255.0 - level * 255.0).astype(np.uint8)
        rgb = np.dstack([gray, gray, gray])
        # 最近邻放大即可，OCR 对双线性插值不敏感，numpy 实现避免依赖 cv2。
        return np.repeat(np.repeat(rgb, 2, axis=0), 2, axis=1)
    except Exception:  # noqa: BLE001
        return img


@dataclass
class Line:
    text: str
    conf: float = 1.0
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


@dataclass
class OcrResult:
    lines: List[Line] = field(default_factory=list)
    elapsed_ms: float = 0.0
    backend: str = ""
    cached: bool = False
    tag: str = ""
    img_w: int = 0
    img_h: int = 0

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)

    def joined(self) -> str:
        return " ".join(l.text for l in self.lines)


# ---------------------------------------------------------------- WinRT 后端
class WinRtBackend:
    name = "winrt"

    def __init__(self) -> None:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine

        self._OcrEngine = OcrEngine
        self._langs = [l.language_tag for l in OcrEngine.available_recognizer_languages]
        self.engine = None
        for tag in ("zh-Hans-CN", "zh-Hans", "zh-CN"):
            if tag in self._langs:
                self.engine = OcrEngine.try_create_from_language(Language(tag))
                if self.engine:
                    break
        if self.engine is None:
            self.engine = OcrEngine.try_create_from_user_profile_languages()
        if self.engine is None:
            raise RuntimeError("系统未安装中文 OCR 语言包")
        self._lock = threading.Lock()

    def recognize(self, img: np.ndarray) -> List[Line]:
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        h, w = img.shape[:2]
        if img.ndim == 2:
            rgb = np.dstack([img] * 3)
        else:
            rgb = img[:, :, :3][:, :, ::-1]  # BGR -> RGB
        rgba = np.dstack([rgb, np.full((h, w, 1), 255, np.uint8)])
        raw = np.ascontiguousarray(rgba).tobytes()
        dw = DataWriter()
        dw.write_bytes(raw)
        sb = SoftwareBitmap.create_copy_from_buffer(
            dw.detach_buffer(), BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.PREMULTIPLIED
        )
        import asyncio

        with self._lock:
            loop = asyncio.new_event_loop()
            try:
                res = loop.run_until_complete(self.engine.recognize_async(sb))
            finally:
                loop.close()
        out: List[Line] = []
        for line in res.lines:
            rect = line.words[0].bounding_rect if line.words else None
            out.append(
                Line(
                    text=normalize_text(line.text),
                    conf=0.95,
                    x=int(rect.x) if rect else 0,
                    y=int(rect.y) if rect else 0,
                    w=int(rect.width) if rect else 0,
                    h=int(rect.height) if rect else 0,
                )
            )
        return out


# ---------------------------------------------------------------- RapidOCR 后端
class RapidBackend:
    name = "rapidocr"

    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR

        self.engine = RapidOCR()
        self._lock = threading.Lock()

    def recognize(self, img: np.ndarray) -> List[Line]:
        with self._lock:
            res, _ = self.engine(img, use_det=True, use_cls=False, use_rec=True)
        out: List[Line] = []
        for item in res or []:
            try:
                box, text, score = item[0], item[1], float(item[2])
            except Exception:  # noqa: BLE001
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            out.append(
                Line(
                    text=normalize_text(text),
                    conf=score,
                    x=int(min(xs)), y=int(min(ys)),
                    w=int(max(xs) - min(xs)), h=int(max(ys) - min(ys)),
                )
            )
        return out


_BACKENDS_CACHE = None


def available_backends() -> Dict[str, bool]:
    out = {"winrt": False, "rapidocr": False}
    try:
        import winrt.windows.media.ocr  # noqa: F401

        out["winrt"] = True
    except Exception:  # noqa: BLE001
        pass
    try:
        import rapidocr_onnxruntime  # noqa: F401

        out["rapidocr"] = True
    except Exception:  # noqa: BLE001
        pass
    return out


# ---------------------------------------------------------------- 统一门面
class OcrEngine:
    def __init__(self, prefer: str = "auto", min_conf: float = 0.55) -> None:
        self.min_conf = min_conf
        self.backend_name = "off"
        self._backend = None
        self._error = ""
        order = ["winrt", "rapidocr"] if prefer in ("auto", "") else [prefer]
        for name in order:
            try:
                if name == "winrt":
                    self._backend = WinRtBackend()
                elif name == "rapidocr":
                    self._backend = RapidBackend()
                else:
                    continue
                self.backend_name = name
                break
            except Exception as exc:  # noqa: BLE001
                self._error = f"{name}: {exc}"
        self._last_hash = 0
        self._last: Optional[OcrResult] = None
        self._lock = threading.Lock()

    @property
    def ready(self) -> bool:
        return self._backend is not None

    @property
    def error(self) -> str:
        return self._error

    def recognize(self, img: np.ndarray) -> OcrResult:
        if self._backend is None or img is None or img.size == 0:
            return OcrResult(backend=self.backend_name)
        t0 = time.perf_counter()
        try:
            lines = self._backend.recognize(img)
        except Exception as exc:  # noqa: BLE001
            self._error = str(exc)
            lines = []
        lines = [l for l in lines if l.text and l.conf >= self.min_conf]
        h, w = img.shape[:2]
        return OcrResult(
            lines=lines,
            elapsed_ms=(time.perf_counter() - t0) * 1000,
            backend=self.backend_name,
            img_w=int(w),
            img_h=int(h),
        )

    # ---------------------------------------------------------- 模糊匹配
    @staticmethod
    def best_match(text: str, candidates: Sequence[str], threshold: float = 0.55) -> Tuple[Optional[str], float]:
        t = compact(text)
        if not t:
            return None, 0.0
        best, score = None, 0.0
        for c in candidates:
            cc = compact(c)
            if not cc:
                continue
            if cc == t:
                return c, 1.0
            if cc in t or t in cc:
                s = 0.86 + 0.14 * (min(len(cc), len(t)) / max(len(cc), len(t)))
            else:
                s = SequenceMatcher(None, cc, t).ratio()
            if s > score:
                best, score = c, s
        return (best, score) if score >= threshold else (None, score)


# ---------------------------------------------------------------- 变化检测
class FrameGate:
    """画面变化门控：先做廉价差分，没变化就不 OCR，省 CPU。"""

    def __init__(self, threshold: float = 2.0, size: Tuple[int, int] = (48, 96)) -> None:
        self.threshold = threshold
        self.size = size
        self._prev: Optional[np.ndarray] = None

    def changed(self, img: np.ndarray) -> bool:
        if img is None or img.size == 0:
            return False
        h, w = self.size[1], self.size[0]
        small = img[:: max(1, img.shape[0] // h), :: max(1, img.shape[1] // w)]
        try:
            import cv2

            small = cv2.resize(small, (w, h), interpolation=cv2.INTER_AREA)
        except Exception:  # noqa: BLE001
            small = small[:h, :w]
        if small.ndim == 3:
            small = small.mean(axis=2)
        small = small.astype(np.float32)
        if self._prev is None or self._prev.shape != small.shape:
            self._prev = small
            return True
        diff = float(np.abs(small - self._prev).mean())
        self._prev = small
        return diff >= self.threshold


class OcrWorker:
    """独立线程 OCR：外部 put 帧，回调拿结果，永不阻塞 UI。"""

    def __init__(self, engine: OcrEngine, on_result: Callable[[OcrResult], None]) -> None:
        self.engine = engine
        self.on_result = on_result
        self._q: Dict[str, tuple] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="ocr-worker", daemon=True)
        self._thread.start()
        self.busy = False

    def put(self, frame: np.ndarray, tag: str = "") -> None:
        # 每个区域各留一帧：海克斯和商店同帧提交时不会互相覆盖
        with self._lock:
            self._q[tag or "_"] = (frame, time.time())

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            frame = None
            tag = ""
            with self._lock:
                if self._q:
                    tag, (frame, _ts) = self._q.popitem()
            if frame is None:
                time.sleep(0.02)
                continue
            self.busy = True
            try:
                res = self.engine.recognize(frame)
                res.tag = tag
                self.on_result(res)
            except Exception:  # noqa: BLE001
                pass
            finally:
                self.busy = False
