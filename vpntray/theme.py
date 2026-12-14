# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Follow the KDE colour scheme (light/dark) in the PyQt5 window.

Plasma 6 ships its platform theme only for Qt 6, so a Qt 5 app would ignore the system scheme.
We read ~/.config/kdeglobals ourselves, build a QPalette (Fusion style) and re-apply it live when
the user switches the scheme in System Settings.
"""
from __future__ import annotations

import configparser
import os
import shutil
from pathlib import Path

from .core import CONFIG_DIR
from .localization import tr
from .qt import MACOS, QAction, QtCore, QtGui, QtWidgets

QFileSystemWatcher, QObject = QtCore.QFileSystemWatcher, QtCore.QObject
QColor, QPalette = QtGui.QColor, QtGui.QPalette

KDEGLOBALS = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "kdeglobals"

# Breeze (light) defaults, used for keys missing in kdeglobals
DEFAULTS = {
    "Window": {"BackgroundNormal": "239,240,241", "ForegroundNormal": "35,38,41", "ForegroundInactive": "112,125,138"},
    "View": {"BackgroundNormal": "255,255,255", "BackgroundAlternate": "247,247,247", "ForegroundNormal": "35,38,41",
             "ForegroundLink": "41,128,185"},
    "Button": {"BackgroundNormal": "252,252,252", "ForegroundNormal": "35,38,41"},
    "Selection": {"BackgroundNormal": "61,174,233", "ForegroundNormal": "20,24,28"},
    "Tooltip": {"BackgroundNormal": "247,247,247", "ForegroundNormal": "35,38,41"},
}


DARK = {
    "Window": {"BackgroundNormal": "49,54,59", "ForegroundNormal": "239,240,241", "ForegroundInactive": "138,145,152"},
    "View": {"BackgroundNormal": "35,38,41", "BackgroundAlternate": "42,46,50", "ForegroundNormal": "239,240,241",
             "ForegroundLink": "94,189,239"},
    "Button": {"BackgroundNormal": "59,64,69", "ForegroundNormal": "239,240,241"},
    "Selection": {"BackgroundNormal": "36,102,141", "ForegroundNormal": "255,255,255"},
    "Tooltip": {"BackgroundNormal": "49,54,59", "ForegroundNormal": "239,240,241"},
}


def _color(cfg, group, key, defaults) -> QColor:
    sec = f"Colors:{group}"
    val = cfg.get(sec, key, fallback=None) if cfg.has_section(sec) else None
    fallback = defaults[group][key]
    for candidate in (val, fallback):
        if candidate:
            try:
                color = QColor(*(int(x) for x in candidate.split(",")[:3]))
                if color.isValid():
                    return color
            except (TypeError, ValueError):
                pass
    return QColor()


def kde_palette(path: Path | None = KDEGLOBALS, defaults=DEFAULTS) -> QPalette:
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    if path:
        try:
            cfg.read(path, encoding="utf-8")
        except (configparser.Error, OSError, UnicodeError):
            pass
    c = lambda g, k: _color(cfg, g, k, defaults)  # noqa: E731
    p = QPalette()
    roles = {
        QPalette.Window: c("Window", "BackgroundNormal"),
        QPalette.WindowText: c("Window", "ForegroundNormal"),
        QPalette.Base: c("View", "BackgroundNormal"),
        QPalette.AlternateBase: c("View", "BackgroundAlternate"),
        QPalette.Text: c("View", "ForegroundNormal"),
        QPalette.Button: c("Button", "BackgroundNormal"),
        QPalette.ButtonText: c("Button", "ForegroundNormal"),
        QPalette.Highlight: c("Selection", "BackgroundNormal"),
        QPalette.HighlightedText: c("Selection", "ForegroundNormal"),
        QPalette.ToolTipBase: c("Tooltip", "BackgroundNormal"),
        QPalette.ToolTipText: c("Tooltip", "ForegroundNormal"),
        QPalette.Link: c("View", "ForegroundLink"),
        QPalette.PlaceholderText: c("Window", "ForegroundInactive"),
    }
    for role, col in roles.items():
        p.setColor(QPalette.All, role, col)
    inactive = c("Window", "ForegroundInactive")
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, inactive)
    return p


def is_dark(p: QPalette) -> bool:
    return p.color(QPalette.Window).lightness() < 128


class ThemeFollower(QObject):
    """Apply the shared theme, following system or KDE changes in automatic mode."""

    def __init__(self, app, on_change=None):
        super().__init__(app)
        self.app, self.on_change = app, on_change
        self.settings = QtCore.QSettings("erastmorgan", "vpn-tray")
        self.directory = CONFIG_DIR / "themes"
        self.mode = self.settings.value("theme", "auto", type=str)
        self.native_palette = QPalette(app.palette())
        self._applying = False
        app.setStyle("Fusion")
        self.watch = QFileSystemWatcher(self)
        if not MACOS:
            app.paletteChanged.connect(self._native_palette_changed)
            if KDEGLOBALS.parent.exists():
                self.watch.addPath(str(KDEGLOBALS.parent))
            self.watch.fileChanged.connect(self.apply)
            self.watch.directoryChanged.connect(self.apply)
        else:
            app.styleHints().colorSchemeChanged.connect(self.apply)
        self.apply()

    def _native_palette_changed(self, palette):
        if not self._applying:
            self.native_palette = QPalette(palette)
            if self.mode == "auto" and not KDEGLOBALS.exists():
                QtCore.QTimer.singleShot(0, self.apply)

    def apply(self, *_):
        if not MACOS and KDEGLOBALS.exists() and str(KDEGLOBALS) not in self.watch.files():
            self.watch.addPath(str(KDEGLOBALS))
        if self.mode == "dark":
            palette = kde_palette(None, DARK)
        elif self.mode == "light":
            palette = kde_palette(None)
        elif self.mode.startswith("custom:"):
            custom = self.directory / Path(self.mode[7:]).name
            palette = kde_palette(custom)
        elif MACOS:
            dark = self.app.styleHints().colorScheme() == QtCore.Qt.ColorScheme.Dark
            palette = kde_palette(None, DARK if dark else DEFAULTS)
        elif KDEGLOBALS.exists():
            palette = kde_palette()
        else:
            palette = self.native_palette
        self._applying = True
        try:
            self.app.setPalette(palette)
        finally:
            self._applying = False
        if self.on_change:
            self.on_change(is_dark(palette))

    def select(self, mode):
        self.mode = mode
        self.settings.setValue("theme", mode)
        self.apply()

    def import_theme(self):
        selected, _ = QtWidgets.QFileDialog.getOpenFileName(
            None, tr("Импорт цветовой схемы"), "", tr("Цветовые схемы KDE (*.colors)"))
        if not selected:
            return
        src = Path(selected)
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            dest = self.directory / src.name
            if dest.exists() and src.resolve() != dest.resolve():
                if QtWidgets.QMessageBox.question(None, tr("Заменить цветовую схему"),
                                                  tr("Заменить «{name}»?", name=src.stem)) != QtWidgets.QMessageBox.Yes:
                    return
            if src.resolve() != dest.resolve():
                shutil.copyfile(src, dest)
            self.select(f"custom:{dest.name}")
        except OSError as error:
            QtWidgets.QMessageBox.warning(None, tr("Импорт цветовой схемы"), str(error))

    def menu(self, parent):
        menu = QtWidgets.QMenu(tr("Цветовая схема"), parent)

        def populate():
            menu.clear()
            options = [("auto", tr("Системная")), ("light", tr("Светлая")), ("dark", tr("Тёмная"))]
            options.extend((f"custom:{p.name}", p.stem) for p in sorted(self.directory.glob("*.colors")))
            for mode, title in options:
                item = QAction(title, menu)
                item.setCheckable(True)
                item.setChecked(self.mode == mode)
                item.triggered.connect(lambda _checked, key=mode: self.select(key))
                menu.addAction(item)
            menu.addSeparator()
            menu.addAction(tr("Импорт цветовой схемы…"), self.import_theme)

        menu.aboutToShow.connect(populate)
        populate()
        return menu
