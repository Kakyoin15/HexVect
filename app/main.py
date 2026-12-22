"""应用入口。"""
from __future__ import annotations

import os
import sys
import traceback

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from .core import paths
from .core.config import Settings
from .core.theme import apply_theme, build_theme, system_is_dark
from .services import gamewin
from .services.dataset import get_dataset
from .services.session import GameSession
from .ui.main_window import NAV, MainWindow
from .ui import widgets
from .ui.widgets import set_theme


def _log_exception(exc_type, exc, tb) -> None:  # noqa: ANN001
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        with open(paths.log_path(), "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except Exception:  # noqa: BLE001
        pass
    sys.__excepthook__(exc_type, exc, tb)


def main() -> int:
    settings = Settings.load()
    if getattr(settings, "compat_mode", False):
        os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
        os.environ["QT_SCALE_FACTOR"] = "1"
    gamewin.set_dpi_aware()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    # 多显示器不同缩放时不让 Windows 把窗口尺寸做四舍五入
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:  # noqa: BLE001
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(paths.APP_NAME)
    app.setApplicationDisplayName(paths.APP_CN)
    app.setQuitOnLastWindowClosed(False)
    sys.excepthook = _log_exception

    # 单实例锁：连续双击 exe 时，第二次只唤醒已有窗口，不再启动第二份
    # OCR/浮层/托盘进程（旧版会累积进程，表现就是“重开几次后卡死”）。
    lock_key = f"HexVect-single-{os.environ.get('USERNAME') or 'user'}"
    probe = QLocalSocket()
    probe.connectToServer(lock_key)
    if probe.waitForConnected(600):
        try:
            probe.write(b"show")
            probe.flush()
            probe.waitForBytesWritten(300)
            probe.disconnectFromServer()
        except Exception:  # noqa: BLE001
            pass
        return 0
    server = QLocalServer(app)
    QLocalServer.removeServer(lock_key)
    server.listen(lock_key)
    app._hexvect_server = server  # type: ignore[attr-defined]  # 防回收
    activate_holder = {"win": None}

    def _activate_existing() -> None:
        try:
            while server.hasPendingConnections():
                conn = server.nextPendingConnection()
                if conn is not None:
                    conn.readAll()
                    conn.disconnectFromServer()
            w = activate_holder.get("win")
            if w is not None:
                w.showNormal()
                w.show()
                w.raise_()
                w.activateWindow()
        except Exception:  # noqa: BLE001
            pass

    server.newConnection.connect(_activate_existing)

    # 仅用于截图/验收：临时强制主题，不落盘
    if os.environ.get("HDA_THEME"):
        settings.theme_mode = os.environ["HDA_THEME"]
        settings.palette = os.environ.get("HDA_PALETTE", "obsidian" if settings.theme_mode == "dark" else "mica")
    mode = settings.theme_mode
    if mode == "system":
        mode = "dark" if system_is_dark() else "light"
    theme = build_theme(mode, settings.palette, settings.accent)
    set_theme(theme)
    from .ui.icons import configure_proxy

    configure_proxy(settings.lcu.proxy_mode, settings.lcu.proxy_url)
    apply_theme(app, theme)

    get_dataset()  # 预热数据
    session = GameSession(settings)

    try:
        from PySide6.QtGui import QIcon

        icon_file = paths.data_dir() / "app_icon.png"
        if icon_file.exists():
            app.setWindowIcon(QIcon(str(icon_file)))
    except Exception:  # noqa: BLE001
        pass

    win = MainWindow(app, settings, session)
    activate_holder["win"] = win
    _activate_existing()
    if os.environ.get("HDA_W") or os.environ.get("HDA_H"):
        # 验收用：先把窗口调到目标尺寸，再让它正常走一遍布局
        win.resize(int(os.environ.get("HDA_W", "1280")), int(os.environ.get("HDA_H", "820")))
        app.processEvents()
    try:
        from .ui.overlay.hud import HudManager

        hud = HudManager(settings, session, win)
        win.attach_hud(hud)
    except Exception:  # noqa: BLE001
        traceback.print_exc()

    flag = paths.disclaimer_flag_path()
    accepted_once = bool(settings.disclaimer_accepted)
    try:
        accepted_once = accepted_once or flag.exists()
    except Exception:  # noqa: BLE001
        pass
    if not accepted_once:
        try:
            from .ui.dialogs.disclaimer import DisclaimerDialog

            dlg = DisclaimerDialog(settings, win)
            dlg.exec()
        except Exception:  # noqa: BLE001
            settings.disclaimer_accepted = True
    if settings.disclaimer_accepted or accepted_once:
        settings.disclaimer_accepted = True
        try:
            flag.parent.mkdir(parents=True, exist_ok=True)
            flag.write_text("accepted", encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    # 启动强提醒：游戏要设为无边框模式（截图/自动化冒烟时跳过，避免阻塞）
    if getattr(settings.overlay, "borderless_reminder", True) and not os.environ.get("HDA_SCREENSHOT"):
        try:
            from .ui.dialogs.borderless import BorderlessReminderDialog

            BorderlessReminderDialog(settings).exec()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    settings.first_run = False
    settings.save()

    # 启动动画：先显示轻量开屏，再让主窗淡入
    try:
        from .ui.splash import StartupSplash

        splash = StartupSplash()
        splash.show()
        app.processEvents()

        def _reveal() -> None:
            try:
                splash.close()
            except Exception:  # noqa: BLE001
                pass
            win.setWindowOpacity(0.0)
            win.show()
            anim = QPropertyAnimation(win, b"windowOpacity", win)
            anim.setDuration(260)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start()
            win._startup_fade = anim  # type: ignore[attr-defined]

        QTimer.singleShot(760, _reveal)
    except Exception:  # noqa: BLE001
        win.show()
    session.start()

    shot = os.environ.get("HDA_SCREENSHOT")
    if shot:
        def _grab() -> None:
            try:
                pg = os.environ.get("HDA_PAGE")
                if pg:
                    win.switch_page(int(pg))
                    app.processEvents()
                tb = os.environ.get("HDA_TAB")
                if tb and "champions" in win.pages:
                    page = win.pages["champions"]
                    page.tabs.set_current(int(tb))
                    page._switch_tab(int(tb))  # noqa: SLF001
                    app.processEvents()
                win.resize(int(os.environ.get("HDA_W", "1280")), int(os.environ.get("HDA_H", "820")))
                app.processEvents()
                QTimer.singleShot(300, _shoot)
                return
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            QTimer.singleShot(10, _shoot)

        def _shoot() -> None:
            try:
                hud = getattr(win, "hud", None)
                pm = win.grab()
                pm.save(shot)
                if hud is not None:
                    hud.preview_all(os.environ.get("HDA_SHOT_SUFFIX", ""))
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            if os.environ.get("HDA_EXIT_HARD"):
                os._exit(0)
            app.quit()

        QTimer.singleShot(int(os.environ.get('HDA_DELAY', '1600')), _grab)
    def _drain() -> None:
        try:
            from PySide6.QtCore import QThreadPool

            QThreadPool.globalInstance().waitForDone(1500)
        except Exception:  # noqa: BLE001
            pass

    from .perf_watch import StallWatch

    watch = StallWatch(paths.user_dir(), lambda: str(NAV[win.stack.currentIndex()][0]) if 0 <= win.stack.currentIndex() < len(NAV) else "")
    watch.start()
    heartbeat = QTimer()
    heartbeat.setInterval(50)
    heartbeat.timeout.connect(watch.beat)
    heartbeat.start()
    app._stall_watch = watch  # 防止被回收
    app._stall_beat = heartbeat  # noqa: SLF001

    app.aboutToQuit.connect(_drain)
    app.aboutToQuit.connect(lambda: session.stop())
    try:
        app.aboutToQuit.connect(hud.close_all)
    except Exception:  # noqa: BLE001
        pass
    app.aboutToQuit.connect(lambda: QLocalServer.removeServer(lock_key))
    return app.exec()
