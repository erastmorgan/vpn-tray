# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Use the same widgets with Qt 5 on Linux and Qt 6 on macOS."""
import sys

MACOS = sys.platform == "darwin"

if MACOS:
    from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets
    from PySide6.QtCore import Signal, Slot
    from PySide6.QtGui import QAction
else:
    from PyQt5 import QtCore, QtGui, QtNetwork, QtWidgets
    from PyQt5.QtCore import pyqtSignal as Signal, pyqtSlot as Slot
    from PyQt5.QtWidgets import QAction
