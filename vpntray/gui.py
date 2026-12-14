# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Tray icon + window (PyQt5; KDE shows it through StatusNotifierItem)."""
from __future__ import annotations

import json
import sys
import time
import traceback
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Dict

from . import backends  # noqa: F401
from .localization import set_language, tr
from .qt import MACOS, QAction, QtCore, QtGui, QtNetwork, QtWidgets, Signal, Slot
from .theme import ThemeFollower, is_dark
from .core import (BACKENDS, STATE_RU, Manager, SingleInstance, State, Status, human_bytes,
                   human_duration, human_rate, runtime_dir)

if MACOS:
    from .macos_dock import dock_is_visible, set_dock_visible
else:
    from PyQt5.QtDBus import QDBusConnection, QDBusServiceWatcher

QObject, QRunnable, Qt = QtCore.QObject, QtCore.QRunnable, QtCore.Qt
QThreadPool, QTimer = QtCore.QThreadPool, QtCore.QTimer
QLocalServer, QLocalSocket = QtNetwork.QLocalServer, QtNetwork.QLocalSocket
QBrush, QColor, QIcon = QtGui.QBrush, QtGui.QColor, QtGui.QIcon
QPainter, QPainterPath, QPen, QPixmap, QCursor = (
    QtGui.QPainter, QtGui.QPainterPath, QtGui.QPen, QtGui.QPixmap, QtGui.QCursor,
)
(
    QAbstractItemView, QApplication, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QMenu, QMessageBox, QPushButton, QSystemTrayIcon, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
) = (
    QtWidgets.QAbstractItemView, QtWidgets.QApplication, QtWidgets.QFileDialog, QtWidgets.QGridLayout,
    QtWidgets.QHBoxLayout, QtWidgets.QHeaderView, QtWidgets.QInputDialog, QtWidgets.QLabel,
    QtWidgets.QMenu, QtWidgets.QMessageBox, QtWidgets.QPushButton, QtWidgets.QSystemTrayIcon,
    QtWidgets.QTableWidget, QtWidgets.QTableWidgetItem, QtWidgets.QVBoxLayout, QtWidgets.QWidget,
)

APP_NAME = "Erast VPN"
SOCKET_NAME = "vpn-tray-show"

COLORS = {
    State.CONNECTED: "#2e9e44",
    State.CONNECTING: "#e0a000",
    State.DISCONNECTING: "#e0a000",
    State.DISCONNECTED: "#8a8f98",
    State.ERROR: "#d03b3b",
}
COLS = ["Имя", "Тип / протокол", "Статус", "Сервер", "Скорость ↓ / ↑", "Трафик ↓ / ↑", "Время"]


def shield_icon(color: str, size: int = 64) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size
    path = QPainterPath()
    path.moveTo(s * .5, s * .06)
    path.lineTo(s * .88, s * .2)
    path.cubicTo(s * .88, s * .62, s * .7, s * .82, s * .5, s * .95)
    path.cubicTo(s * .3, s * .82, s * .12, s * .62, s * .12, s * .2)
    path.closeSubpath()
    p.setPen(QPen(QColor("#ffffff"), s * .05))
    p.setBrush(QBrush(QColor(color)))
    p.drawPath(path)
    p.setPen(QPen(QColor("#ffffff"), s * .08, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if color == COLORS[State.CONNECTED]:
        chk = QPainterPath()
        chk.moveTo(s * .32, s * .5)
        chk.lineTo(s * .45, s * .63)
        chk.lineTo(s * .69, s * .37)
        p.setBrush(Qt.NoBrush)
        p.drawPath(chk)
    p.end()
    return QIcon(pm)


class Signals(QObject):
    done = Signal(object, object, object)  # callback, result, error


class Job(QRunnable):
    def __init__(self, fn, callback, *args):
        super().__init__()
        self.fn, self.callback, self.args, self.sig = fn, callback, args, Signals()

    def run(self):
        try:
            self.sig.done.emit(self.callback, self.fn(*self.args), None)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.sig.done.emit(self.callback, None, str(e))


def external_ip() -> str:
    with urllib.request.urlopen("https://ifconfig.me/ip", timeout=8) as r:
        return r.read().decode().strip()


class Window(QWidget):
    def __init__(self, app: "TrayApp"):
        super().__init__()
        self.app = app
        self.setWindowTitle(APP_NAME)
        if MACOS:
            self.close_shortcut = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Close, self)
            self.close_shortcut.activated.connect(self.close)
        self.setWindowIcon(shield_icon(COLORS[State.CONNECTED]))
        self.setMinimumSize(360, 300)
        self.resize(1080, 420)
        lay = QVBoxLayout(self)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([tr(col) for col in COLS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.cellDoubleClicked.connect(self._double)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._ctx)
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        lay.addWidget(self.table)

        self.buttons_layout = QGridLayout()
        self.b_conn = QPushButton(tr("Подключить"))
        self.b_disc = QPushButton(tr("Отключить"))
        self.b_ren = QPushButton(tr("Переименовать…"))
        self.b_proto = QPushButton(tr("Подпись протокола…"))
        self.b_refresh = QPushButton(tr("Обновить список"))
        self.b_ip = QPushButton(tr("Внешний IP"))
        self.b_add = QPushButton(tr("Добавить профиль…"))
        self.b_theme = QPushButton(tr("Цветовая схема"))
        self.b_theme.setMenu(self.app.theme.menu(self.b_theme))
        self.ip_label = QLabel("")
        self.b_conn.clicked.connect(lambda: self.app.connect_vpn(self.selected()))
        self.b_disc.clicked.connect(lambda: self.app.disconnect_vpn(self.selected()))
        self.b_ren.clicked.connect(lambda: self.app.rename_vpn(self.selected(), self))
        self.b_proto.clicked.connect(lambda: self.app.set_protocol(self.selected(), self))
        self.b_refresh.clicked.connect(self.app.rediscover)
        self.b_ip.clicked.connect(self.app.check_ip)
        self.b_add.clicked.connect(self.app.add_profile)
        self.buttons = [self.b_conn, self.b_disc, self.b_ren, self.b_proto, self.b_refresh, self.b_ip]
        if self.app.importers:
            self.buttons.append(self.b_add)
        self.buttons.append(self.b_theme)
        self._button_columns = 0
        self._layout_buttons()
        lay.addLayout(self.buttons_layout)
        lay.addWidget(self.ip_label)
        ks = QHBoxLayout()
        self.b_ks = QPushButton("Kill switch")
        self.b_ks.setCheckable(True)
        self.b_ks.clicked.connect(lambda checked: self.app.set_killswitch(checked))
        self.ks_label = QLabel("")
        self.ks_label.setWordWrap(True)
        self.agent_label = QLabel("")
        self.agent_label.setWordWrap(True)
        ks.addWidget(self.b_ks)
        ks.addWidget(self.ks_label, 1)
        ks.addWidget(self.agent_label)
        if not MACOS:
            lay.addLayout(ks)
        else:
            for widget in (self.b_ks, self.ks_label, self.agent_label):
                widget.hide()
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setTextFormat(Qt.PlainText)
        lay.addWidget(self.msg)
        self._ids = []

    def _layout_buttons(self):
        step = max(b.sizeHint().width() for b in self.buttons) + 10
        columns = max(1, min(len(self.buttons), (self.width() - 24) // step))
        if self._button_columns == columns:
            return
        self._button_columns = columns
        for button in self.buttons:
            self.buttons_layout.removeWidget(button)
        for index, button in enumerate(self.buttons):
            self.buttons_layout.addWidget(button, index // columns, index % columns)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "buttons"):
            self._layout_buttons()

    def selected(self):
        r = self.table.currentRow()
        return self._ids[r] if 0 <= r < len(self._ids) else None

    def _double(self, row, col):
        pid = self._ids[row]
        if col == 0:
            self.app.rename_vpn(pid, self)
        else:
            self.app.toggle_vpn(pid)

    def _ctx(self, pos):
        pid = self.selected()
        if not pid:
            return
        m = QMenu(self)
        st = self.app.statuses.get(pid)
        if st and (st.state == State.CONNECTED or st.can_disconnect):
            m.addAction(tr("Отключить"), lambda: self.app.disconnect_vpn(pid))
        else:
            m.addAction(tr("Подключить"), lambda: self.app.connect_vpn(pid))
        m.addAction(tr("Переименовать…"), lambda: self.app.rename_vpn(pid, self))
        m.addAction(tr("Подпись протокола…"), lambda: self.app.set_protocol(pid, self))
        if self.app.can_remove(pid):
            m.addAction(tr("Удалить профиль…"), lambda: self.app.remove_profile(pid))
        m.exec_(self.table.viewport().mapToGlobal(pos))

    def _sync_buttons(self):
        pid = self.selected()
        st = self.app.statuses.get(pid) if pid else None
        busy = self.app.busy
        active = bool(st and (st.state == State.CONNECTED or st.can_disconnect))
        self.b_conn.setEnabled(bool(pid) and not busy and not active)
        self.b_disc.setEnabled(bool(pid) and not busy and active)
        self.b_ren.setEnabled(bool(pid))
        self.b_proto.setEnabled(bool(pid))

    def refresh_service(self, ks_on, desired_name, agent_text, agent_ok):
        self.b_ks.setChecked(ks_on)
        self.b_ks.setText(tr("Kill switch: ВКЛ") if ks_on else tr("Kill switch: выкл"))
        self.ks_label.setText(
            (tr("интернет только через VPN") if ks_on else tr("внимание: без VPN трафик идёт напрямую"))
            + (tr(" · держу подключённым: «{name}»", name=desired_name) if desired_name else tr(" · авто-переподключение: нет")))
        self.agent_label.setText(agent_text)
        warning = "#ff9b9d" if is_dark(self.palette()) else "#a21d20"
        self.agent_label.setStyleSheet("" if agent_ok else f"color: {warning}; font-weight: bold;")

    def refresh(self, profiles, statuses: Dict[str, Status]):
        sel = self.selected()
        self._ids = [p.id for p in profiles]
        self.table.setRowCount(len(profiles))
        now = time.time()
        for r, p in enumerate(profiles):
            st = statuses.get(p.id) or Status()
            srv = st.server_ip or st.server_host or "—"
            if st.server_port:
                srv += f":{st.server_port}"
            if st.server_host and st.server_ip and st.server_host != st.server_ip:
                srv += f"  ({st.server_host})"
            on = st.state == State.CONNECTED
            vals = [
                p.name,
                st.protocol,
                tr(STATE_RU.get(st.state, st.state)) + (f" — {st.detail}" if st.state == State.ERROR else ""),
                srv,
                f"{human_rate(st.rx_rate)} / {human_rate(st.tx_rate)}" if on else "—",
                f"{human_bytes(st.rx_bytes)} / {human_bytes(st.tx_bytes)}" if on else "—",
                human_duration(now - st.since) if on and st.since else "—",
            ]
            for c, v in enumerate(vals):
                it = self.table.item(r, c)
                if it is None:
                    it = QTableWidgetItem()
                    self.table.setItem(r, c, it)
                if it.text() != v:
                    it.setText(v)
                if c == 0:
                    it.setIcon(shield_icon(COLORS.get(st.state, COLORS[State.ERROR]), 32))
                    it.setToolTip(f"ID: {p.id}\n" + tr("Интерфейс: {interface}", interface=st.iface or "—")
                                  + "\n" + tr("Полный туннель: {value}", value=tr("да" if p.full_tunnel else "нет")))
        if sel in self._ids:
            self.table.selectRow(self._ids.index(sel))
        self._sync_buttons()

    def closeEvent(self, e):  # close = hide to tray (or quit in --window mode)
        if self.app.tray is None:
            e.accept()
            self.app.qapp.quit()
            return
        e.ignore()
        self.hide()
        if self.app.cocoa:
            set_dock_visible(False)


class TrayApp(QObject):
    def __init__(self, qapp: QApplication, with_tray: bool = True, listen: bool = True):
        super().__init__()
        self.qapp = qapp
        self.cocoa = MACOS and qapp.platformName() == "cocoa"
        self.theme = ThemeFollower(qapp)
        self.importers = [b for b in BACKENDS.values() if b.import_extensions]
        self.m = Manager()
        self.pool = QThreadPool.globalInstance()
        self.statuses: Dict[str, Status] = {}
        self.busy = False
        self._polling = False
        self._prev_state: Dict[str, str] = {}

        self.win = Window(self)
        self.tray = None
        self.menu = QMenu()
        self.menu.setToolTipsVisible(True)
        self.theme_menu = self.theme.menu(self.menu)
        self._run(self._load_profiles, self._profiles_loaded)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)
        if not with_tray:
            return
        self.tray = QSystemTrayIcon(shield_icon(COLORS[State.DISCONNECTED]))
        self.tray.setToolTip(APP_NAME)
        self.tray.setContextMenu(self.menu)
        if not MACOS:
            self.tray.activated.connect(self._activated)
        self.tray.show()

        # Plasma's tray (StatusNotifierWatcher) restarted => register the icon again
        if not MACOS:
            self.sni_watch = QDBusServiceWatcher(
                "org.kde.StatusNotifierWatcher", QDBusConnection.sessionBus(),
                QDBusServiceWatcher.WatchForRegistration, self,
            )
            self.sni_watch.serviceRegistered.connect(self._reregister)
        # "show window" requests from a second launch
        if listen:
            QLocalServer.removeServer(SOCKET_NAME)
            self.server = QLocalServer(self)
            self.server.newConnection.connect(self._show_request)
            self.server.listen(SOCKET_NAME)

    # -- plumbing ----------------------------------------------------------
    def _run(self, fn, cb=None, *args):
        job = Job(fn, cb, *args)
        job.sig.done.connect(self._job_finished, Qt.QueuedConnection)
        self.pool.start(job)

    @Slot(object, object, object)
    def _job_finished(self, callback, result, error):
        if callback is not None:
            callback(result, error)

    def _load_profiles(self):
        if MACOS and not self.m.store.path.exists():
            from .backends.xray_macos import migrate_previous_profile
            migrate_previous_profile(self.m)
        self.m.discover()

    def _profiles_loaded(self, _result, error):
        if error:
            self.say(error, error=True)
        self.poll()

    def _reregister(self, *_):
        if self.tray is None:
            return
        self.tray.hide()
        self.tray.show()

    def _show_request(self):
        c = self.server.nextPendingConnection()
        if c:
            c.disconnectFromServer()
        self.show_window()

    def show_window(self):
        if self.cocoa:
            set_dock_visible(True)
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()
        self.poll()

    def _activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.menu.popup(QCursor.pos())
        elif reason == QSystemTrayIcon.DoubleClick:
            self.show_window()

    def say(self, text: str, error=False):
        self.win.msg.setText(text)
        if self.tray:
            self.tray.showMessage(APP_NAME, text,
                                  QSystemTrayIcon.Critical if error else QSystemTrayIcon.Information, 4000)

    # -- polling -----------------------------------------------------------
    def poll(self):
        if self._polling:
            return
        self._polling = True
        self._run(self._collect, self._polled)

    def _collect(self):
        profiles = self.m.profiles()
        statuses = {p.id: self.m.status(p.id) for p in profiles}
        st = self.m.state.read()
        try:
            hb = json.loads((runtime_dir() / "agent.json").read_text())
        except (OSError, ValueError):
            hb = {}
        return profiles, statuses, st, hb

    def _polled(self, res, err):
        self._polling = False
        if err or res is None:
            return
        profiles, statuses, st, hb = res
        self.service = (st, hb)
        self.statuses = statuses
        for p in profiles:
            s = statuses[p.id].state
            prev = self._prev_state.get(p.id)
            if self.tray and prev and prev != s and s in (State.CONNECTED, State.DISCONNECTED) and not self.busy:
                self.tray.showMessage(APP_NAME, f"{p.name}: {tr(STATE_RU[s])}", QSystemTrayIcon.Information, 3000)
            self._prev_state[p.id] = s
        self._update_tray(profiles, statuses)
        if self.win.isVisible():
            self.win.refresh(profiles, statuses)
            age = time.time() - hb.get("ts", 0)
            agent_ok = age < 20
            agent_text = (tr("агент: работает ({detail})", detail=hb.get("last", "")) if agent_ok
                          else tr("агент: НЕ ОТВЕЧАЕТ — авто-переподключение не работает"))
            desired = st.get("desired")
            dname = self.m.store.profiles[desired].name if desired in self.m.store.profiles else ""
            if not MACOS:
                self.win.refresh_service(bool(st.get("killswitch")), dname, agent_text, agent_ok)

    def _update_tray(self, profiles, statuses):
        if self.tray is None:
            return
        on = [p for p in profiles if statuses[p.id].state == State.CONNECTED]
        can_stop = [p for p in profiles if p in on or statuses[p.id].can_disconnect]
        failed = any(statuses[p.id].state == State.ERROR for p in profiles)
        trans = any(statuses[p.id].state in (State.CONNECTING, State.DISCONNECTING) for p in profiles)
        state = (State.CONNECTING if trans else State.CONNECTED if on else
                 State.ERROR if failed else State.DISCONNECTED)
        color = COLORS[state]
        self.tray.setIcon(shield_icon(color))
        lines = []
        for p in profiles:
            st = statuses[p.id]
            line = f"{p.name}: {tr(STATE_RU[st.state])}"
            if st.state == State.CONNECTED:
                line += f"  ↓{human_rate(st.rx_rate)} ↑{human_rate(st.tx_rate)}"
            lines.append(line)
        self.tray.setToolTip(APP_NAME + "\n" + "\n".join(lines))
        # rebuild menu only when something relevant changed
        key = tuple((p.id, p.name, statuses[p.id].state, statuses[p.id].can_disconnect) for p in profiles) + (
            self.busy, getattr(self, "service", ({}, {}))[0].get("killswitch"))
        if getattr(self, "_menu_key", None) == key:
            return
        self._menu_key = key
        self.menu.clear()
        self.menu.addAction(tr("Открыть окно VPN"), self.show_window)
        self.menu.addSeparator()
        name_counts = Counter(profile.name for profile in profiles)
        ordinals = Counter()
        for p in profiles:
            st = statuses[p.id]
            ordinals[p.name] += 1
            name = p.name if name_counts[p.name] == 1 else f"{p.name} ({ordinals[p.name]})"
            a = QAction(shield_icon(COLORS.get(st.state, COLORS[State.ERROR]), 32),
                        f"{name} — {tr(STATE_RU[st.state])}", self.menu)
            if st.server_host:
                a.setToolTip(f"{st.server_host}:{st.server_port}" if st.server_port else st.server_host)
            a.setCheckable(True)
            a.setChecked(st.state == State.CONNECTED or st.can_disconnect)
            a.setEnabled(not self.busy and (st.state in (State.CONNECTED, State.DISCONNECTED, State.ERROR) or st.can_disconnect))
            a.triggered.connect(lambda _c, pid=p.id: self.toggle_vpn(pid))
            self.menu.addAction(a)
        self.menu.addSeparator()
        if self.importers:
            add = self.menu.addAction(tr("Добавить профиль…"), self.add_profile)
            add.setEnabled(not self.busy)
        if not MACOS:
            ks_on = bool(getattr(self, "service", ({}, {}))[0].get("killswitch", True))
            ks = self.menu.addAction(tr("Kill switch (интернет только через VPN)"))
            ks.setCheckable(True)
            ks.setChecked(ks_on)
            ks.triggered.connect(self.set_killswitch)
        self.menu.addMenu(self.theme_menu)
        dis = self.menu.addAction(tr("Отключить все"), self.disconnect_all)
        dis.setEnabled(bool(can_stop) and not self.busy)
        self.menu.addAction(tr("Выход"), self.qapp.quit)

    # -- actions -----------------------------------------------------------
    def _op(self, label, fn, *args):
        if self.busy:
            return
        self.busy = True
        self.win.msg.setText(label + "…")
        self._menu_key = None
        self.poll()

        def done(_res, err):
            self.busy = False
            self._menu_key = None
            if err:
                self.say(tr("{action}: ошибка — {detail}", action=label, detail=err), error=True)
            else:
                self.say(tr("{action}: готово", action=label))
            self.poll()
        self._run(fn, done, *args)

    def toggle_vpn(self, pid):
        st = self.statuses.get(pid)
        if st and (st.state == State.CONNECTED or st.can_disconnect):
            self.disconnect_vpn(pid)
        else:
            self.connect_vpn(pid)

    def connect_vpn(self, pid):
        if pid:
            name = self.m.get(pid).name
            self._op(tr("Подключение «{name}»", name=name), lambda: self.m.connect(pid, log=lambda s: None, remember=not MACOS))

    def disconnect_vpn(self, pid):
        if pid:
            self._op(tr("Отключение «{name}»", name=self.m.get(pid).name), lambda: self.m.disconnect(pid, remember=not MACOS))

    def disconnect_all(self):
        ids = [pid for pid, st in self.statuses.items() if st.state == State.CONNECTED or st.can_disconnect]
        self._op(tr("Отключение всех VPN"), lambda: [self.m.disconnect(i, remember=not MACOS) for i in ids])

    def add_profile(self):
        if self.busy or not self.importers:
            return
        self.show_window()
        importer = self.importers[0]
        if len(self.importers) > 1:
            titles = [b.title for b in self.importers]
            title, ok = QInputDialog.getItem(self.win, tr("Добавить профиль"), tr("Тип VPN"), titles, 0, False)
            if not ok:
                return
            importer = self.importers[titles.index(title)]
        patterns = " ".join(f"*.{ext}" for ext in importer.import_extensions)
        filename, _ = QFileDialog.getOpenFileName(self.win, tr("Выберите профиль"), "", f"{importer.title} ({patterns})")
        if not filename:
            return
        name, ok = QInputDialog.getText(self.win, tr("Добавить профиль"), tr("Имя профиля"), text=Path(filename).stem)
        if not ok or not name.strip():
            return

        def import_file():
            with Path(filename).open(encoding="utf-8") as file:
                data = file.read(1_048_577)
            if len(data) > 1_048_576:
                raise ValueError(tr("Размер профиля превышает 1 МБ."))
            return self.m.import_profile(importer.key, name, data)

        self._op(tr("Добавление профиля"), import_file)

    def can_remove(self, pid):
        profile = self.m.get(pid)
        return not BACKENDS[profile.backend].auto_discover

    def remove_profile(self, pid):
        name = self.m.get(pid).name
        if QMessageBox.question(self.win, tr("Удалить профиль"), tr("Удалить «{name}»?", name=name)) == QMessageBox.Yes:
            self._op(tr("Удаление профиля"), self.m.remove_profile, pid)

    def set_killswitch(self, on: bool):
        on = bool(on)
        if not on:
            r = QMessageBox.question(self.win, "Kill switch",
                                     tr("Выключить kill switch? Без VPN трафик пойдёт напрямую в интернет."))
            if r != QMessageBox.Yes:
                self._menu_key = None
                self.poll()
                return
        self.m.state.update(killswitch=on)
        self._op(tr("Включение kill switch" if on else "Выключение kill switch"), self.m.apply_killswitch, on)

    def rename_vpn(self, pid, parent):
        if not pid:
            return
        p = self.m.get(pid)
        name, ok = QInputDialog.getText(parent, tr("Переименовать VPN"), tr("Новое имя:"), text=p.name)
        if ok and name.strip():
            self.m.rename(pid, name)
            self._menu_key = None
            self.poll()

    def set_protocol(self, pid, parent):
        if not pid:
            return
        p = self.m.get(pid)
        cur = p.params.get("user_protocol", "")
        val, ok = QInputDialog.getText(parent, tr("Подпись протокола"),
                                       tr("Как показывать тип/протокол (пусто — автоматически):"), text=cur)
        if ok:
            if val.strip():
                p.params["user_protocol"] = val.strip()
            else:
                p.params.pop("user_protocol", None)
            self.m.store.save()
            self.poll()

    def rediscover(self):
        self._run(self.m.discover, lambda *_: self.poll())

    def check_ip(self):
        self.win.ip_label.setText(tr("Внешний IP: …"))
        self._run(external_ip, lambda ip, err: self.win.ip_label.setText(
            tr("Внешний IP: {ip}", ip=ip) if ip else tr("Внешний IP: ошибка ({error})", error=err)))


def main():
    if not MACOS:
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    language = next((arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--language=")),
                    QtCore.QLocale.system().name())
    set_language(language)
    qapp = QApplication(sys.argv)
    qapp.setApplicationName(APP_NAME)
    qapp.setDesktopFileName("vpn-tray")
    if "--self-test" in sys.argv:
        app = TrayApp(qapp, with_tray=True, listen=False)
        app.show_window()
        app._update_tray([], {})
        assert app.menu.actions()[0].text() == tr("Открыть окно VPN")
        assert app.win.table.horizontalHeaderItem(0).text() == tr("Имя")
        qapp.processEvents()
        if app.cocoa:
            assert dock_is_visible()
        app.win.close()
        qapp.processEvents()
        assert not app.win.isVisible()
        assert app.tray.isVisible()
        if app.cocoa:
            assert not dock_is_visible()
        app.show_window()
        qapp.processEvents()
        if app.cocoa:
            assert dock_is_visible()
        app.win.close()
        app.pool.waitForDone()
        qapp.processEvents()
        print(APP_NAME)
        return 0
    window_only = "--window" in sys.argv          # details window opened from the Plasma applet
    qapp.setQuitOnLastWindowClosed(window_only)
    lock = SingleInstance("vpn-tray-window" if window_only else "vpn-tray")
    if not lock.acquire():
        if not window_only:
            s = QLocalSocket()
            s.connectToServer(SOCKET_NAME)
            s.waitForConnected(1000)
            s.disconnectFromServer()
        print(tr("vpn-tray уже запущен"), file=sys.stderr)
        return 0
    if not window_only and not MACOS:
        # the tray may start before Plasma's panel: wait for it instead of dying
        for _ in range(60):
            if QSystemTrayIcon.isSystemTrayAvailable():
                break
            time.sleep(1)
    app = TrayApp(qapp, with_tray=not window_only)
    if window_only or "--show" in sys.argv or (MACOS and not app.m.profiles()):
        app.show_window()
    return qapp.exec_()


if __name__ == "__main__":
    sys.exit(main())
