"""连点 Logo 彩蛋：置顶小窗播放随包视频。"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl, QPoint
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..core import paths
from .widgets import T


class EasterVideo(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("HexVect 彩蛋")
        self.resize(420, 320)
        self.setFixedSize(420, 320)
        self._drag: Optional[QPoint] = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._bar = QWidget()
        self._bar.setFixedHeight(34)
        self._bar.setStyleSheet(f"background: {T().bg1}; border-top-left-radius: 12px; border-top-right-radius: 12px;")
        bl = QHBoxLayout(self._bar)
        bl.setContentsMargins(12, 4, 6, 4)
        title = QLabel("HexVect · 彩蛋")
        title.setStyleSheet(f"color: {T().text2}; font-size: 11px;")
        bl.addWidget(title)
        bl.addStretch(1)
        close = QPushButton("关闭")
        close.setFixedSize(58, 24)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(
            f"QPushButton {{ border: none; color: {T().text2}; background: transparent; font-size: 16px; }}"
            f"QPushButton:hover {{ color: {T().text}; background: {T().bg3}; border-radius: 6px; }}"
        )
        close.clicked.connect(self.close)
        bl.addWidget(close)
        root.addWidget(self._bar)
        self.canvas = QLabel()
        self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas.setMinimumHeight(220)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.canvas.setStyleSheet("background: #000;")
        root.addWidget(self.canvas, 1)
        self._frame_pm: Optional[QPixmap] = None
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.65)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.player.setVideoSink(self.sink)
        asset = paths.asset_dir() / "easter.mp4"
        if not asset.exists():
            asset = Path(__file__).resolve().parent.parent / "assets" / "easter.mp4"
        self.player.setSource(QUrl.fromLocalFile(str(asset)))
        self.player.play()

    def keyPressEvent(self, e):  # noqa: ANN001
        if e.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)

    def _on_frame(self, frame) -> None:  # noqa: ANN001
        img = frame.toImage()
        if img.isNull():
            return
        self._frame_pm = QPixmap.fromImage(img)
        self._fit_frame()

    def _fit_frame(self) -> None:
        if self._frame_pm is None:
            return
        self.canvas.setPixmap(self._frame_pm.scaled(
            self.canvas.size(), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, e):  # noqa: ANN001
        super().resizeEvent(e)
        self._fit_frame()

    def mousePressEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() <= 34:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):  # noqa: ANN001
        if self._drag is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        self._drag = None
        super().mouseReleaseEvent(e)

    def showEvent(self, e):  # noqa: ANN001
        super().showEvent(e)
        from PySide6.QtGui import QGuiApplication
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2,
                  scr.center().y() - self.height() // 2)

    def closeEvent(self, e):  # noqa: ANN001
        try:
            self.player.stop()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(e)


_ACTIVE: Optional[EasterVideo] = None


def show_easter_video(parent: Optional[QWidget] = None) -> None:
    global _ACTIVE
    if _ACTIVE is not None:
        try:
            _ACTIVE.close()
        except Exception:  # noqa: BLE001
            pass
    _ACTIVE = EasterVideo(parent)
    _ACTIVE.show()
    _ACTIVE.raise_()
    _ACTIVE.activateWindow()
