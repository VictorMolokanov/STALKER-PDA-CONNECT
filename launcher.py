#!/usr/bin/env python3
"""Лаунчер STALKER PDA: вибір гри чи мода, вмикання PDA, адреса й QR-код.

Вікно лише керує службою. Якщо його закрити, PDA працює далі.
"""
import os
import re
import sys
import threading
import time
from pathlib import Path

import texts
from texts import leave, msg, plain, show, word

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    leave(word("launcher.need_pyside"))

import installs
import live_check
import network
import pairing
import qr
import settings
import share
from pda_ui import game_languages
from installs import BAD, OK, UNKNOWN, describe
from mod_dialog import CheckLive, FindMod
from profiles import USER_DIR, load_profiles
from service import ServiceError, control

HERE = Path(__file__).resolve().parent
COLORS = {OK: "#8fbf4d", BAD: "#e0694f", UNKNOWN: "#e7a80c"}
FAN_NOTICE = msg("launcher.fan")
GAME_PAGE = "https://store.steampowered.com/app/4500/"
SOURCE = "https://github.com/VictorMolokanov/STALKER-PDA-CONNECT"
MARKS = {OK: "✓", BAD: "✗", UNKNOWN: "?"}

STYLE = """
* { font-size: 14px; color: #c9bfa8; }
QWidget#root, QDialog, QMessageBox { background: #12130f; }
QFrame#card { background: #1a1b16; border: 1px solid #3f3c30; border-radius: 4px; }
QLabel#title { font-size: 22px; color: #e7dfc8; }
QLabel#section { color: #9a917c; font-size: 12px; }
QLabel#address { font-size: 28px; font-weight: bold; color: #e7a80c; }
QLabel#error { color: #e0694f; }
QListWidget { background: #1a1b16; border: 1px solid #3f3c30; border-radius: 4px; outline: 0; }
QListWidget::item { padding: 10px 8px; border-bottom: 1px solid #2a291f; }
QListWidget::item:selected { background: #3a321a; color: #e7dfc8; }
QPushButton { background: #26261d; border: 1px solid #575343; border-radius: 4px; padding: 7px 14px; }
QPushButton:hover { background: #34332a; }
QPushButton:focus, QCheckBox:focus, QSpinBox:focus, QLineEdit:focus { border: 1px solid #e7a80c; }
QPushButton:disabled { color: #6b6555; border-color: #34322a; }
QPushButton#power { font-size: 18px; font-weight: bold; padding: 12px; background: #4c3d10; border-color: #e7a80c; color: #ffe2a0; }
QPushButton#power[on="true"] { background: #26261d; border-color: #575343; color: #c9bfa8; }
QPushButton#power:disabled { background: #1d1d17; color: #6b6555; border-color: #34322a; }
QComboBox, QComboBox QAbstractItemView { background: #0d0e0b; border: 1px solid #3f3c30; border-radius: 3px; padding: 5px; }
QLabel#code { font-size: 48px; font-weight: bold; color: #e7a80c; }
QLineEdit, QSpinBox, QPlainTextEdit { background: #0d0e0b; border: 1px solid #3f3c30; border-radius: 3px; padding: 5px; }
QTableWidget { background: #1a1b16; border: 1px solid #3f3c30; border-radius: 4px; }
QHeaderView::section { background: #26261d; color: #9a917c; border: 0; padding: 5px; }
QProgressBar { background: #0d0e0b; border: 1px solid #3f3c30; border-radius: 3px; max-height: 12px; }
QProgressBar::chunk { background: #e7a80c; }
QScrollBar:vertical { background: #1a1b16; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #575343; border-radius: 4px; min-height: 30px; margin: 2px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QCheckBox::indicator { width: 16px; height: 16px; background: #0d0e0b; border: 1px solid #575343; border-radius: 3px; }
QCheckBox::indicator:checked { background: #e7a80c; }
QCheckBox::indicator:focus { border-color: #e7a80c; }
QScrollArea { border: 0; background: transparent; }
QWidget#side { background: transparent; }
QToolTip { background: #26261d; color: #c9bfa8; border: 1px solid #575343; }
"""


class QrView(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(185, 185)
        self.cells = None

    def show_text(self, text):
        self.cells = qr.matrix(text) if text else None
        self.setVisible(bool(text))
        self.update()

    def paintEvent(self, _event):
        if not self.cells:
            return
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtCore.Qt.GlobalColor.white)
        step = self.width() // (len(self.cells) + 8)
        edge = (self.width() - step * len(self.cells)) // 2
        for r, row in enumerate(self.cells):
            for c, dark in enumerate(row):
                if dark:
                    painter.fillRect(edge + c * step, edge + r * step, step, step, QtCore.Qt.GlobalColor.black)


def stamp(paths):
    """Відбиток файлів: змінюється, коли якийсь додано, прибрано чи переписано."""
    out = []
    for path in paths:
        try:
            out.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            pass
    return sorted(out)


def profile_stamp():
    return stamp(list(HERE.glob("profiles/*/profile.json")) + list(USER_DIR.glob("*.json")))


def code_stamp():
    return stamp(list(HERE.glob("*.py")) + list(HERE.glob("lang/*.json")))


class Launcher(QtWidgets.QWidget):
    polled = QtCore.Signal(dict)
    described = QtCore.Signal(int, list)
    finished = QtCore.Signal(str)
    spoken = QtCore.Signal(int, str, list)
    checkable = QtCore.Signal(int)
    renewed = QtCore.Signal()  # змінено мову: вікно складається наново
    speeches = {}              # мови, знайдені у файлах ігор: читати їх щоразу довго

    def __init__(self, service):
        super().__init__(objectName="root")
        self.service, self.config = service, settings.load()
        self.profiles, self.broken, self.now = {}, [], {}
        self.busy = ""            # що саме зараз виконується
        self.error = ""
        self.checks = 0           # номер останньої перевірки теки
        self.wake, self.closing = threading.Event(), False
        self.setWindowTitle("STALKER PDA " + texts.VERSION)
        self.resize(960, 720)
        self.setMinimumSize(760, 480)
        self.build()
        self.polled.connect(self.on_poll)
        self.described.connect(self.on_described)
        self.finished.connect(self.on_finished)
        self.spoken.connect(self.on_spoken)
        self.checkable.connect(lambda number: self.probe.setVisible(number == self.checks))
        self.source_seen, self.outdated = code_stamp(), False
        self.reload(self.config["profile"])
        threading.Thread(target=self.poll, daemon=True).start()

    # Вікно

    def build(self):
        outer = QtWidgets.QHBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(14)

        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel(word("launcher.games"), objectName="section"))
        self.list = QtWidgets.QListWidget()
        self.list.setFixedWidth(270)
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setIconSize(QtCore.QSize(28, 28))
        self.list.currentRowChanged.connect(self.select)
        left.addWidget(self.list, 1)
        add = QtWidgets.QPushButton(word("launcher.add_mod"))
        add.clicked.connect(self.add_mod)
        left.addWidget(add)
        self.give = QtWidgets.QPushButton(word("launcher.share"))
        self.give.setToolTip(word("launcher.share_tip"))
        self.give.clicked.connect(self.share_client)
        left.addWidget(self.give)
        outer.addLayout(left)

        side = QtWidgets.QWidget(objectName="side")
        right = QtWidgets.QVBoxLayout(side)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(side)
        area.viewport().setAutoFillBackground(False)
        column = QtWidgets.QVBoxLayout()
        column.setSpacing(10)
        column.addWidget(area, 1)
        outer.addLayout(column, 1)

        self.title = QtWidgets.QLabel(objectName="title")
        self.title.setWordWrap(True)
        self.about = QtWidgets.QLabel()
        self.about.setWordWrap(True)
        right.addWidget(self.title)
        right.addWidget(self.about)

        card = QtWidgets.QFrame(objectName="card")
        box = QtWidgets.QVBoxLayout(card)
        self.rows = QtWidgets.QLabel()
        self.rows.setWordWrap(True)
        self.rows.setTextFormat(QtCore.Qt.TextFormat.RichText)
        self.rows.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.rows)
        self.place = QtWidgets.QComboBox()
        self.place.setToolTip(word("launcher.place_tip"))
        self.place.activated.connect(lambda index: self.use_folder(self.place.itemData(index)))
        box.addWidget(self.place)
        self.speech_row = QtWidgets.QWidget()
        line = QtWidgets.QHBoxLayout(self.speech_row)
        line.setContentsMargins(0, 0, 0, 0)
        self.speech = QtWidgets.QComboBox()
        self.speech.setToolTip(word("launcher.game_language_tip"))
        self.speech.activated.connect(lambda index: self.set_speech(self.speech.itemData(index)))
        line.addWidget(QtWidgets.QLabel(word("launcher.game_language")))
        line.addWidget(self.speech)
        line.addStretch(1)
        self.speech_row.hide()
        box.addWidget(self.speech_row)
        line = QtWidgets.QHBoxLayout()
        self.folder = QtWidgets.QPushButton(word("launcher.choose"))
        self.folder.clicked.connect(self.pick_folder)
        self.auto = QtWidgets.QPushButton(word("launcher.auto"))
        self.auto.clicked.connect(self.forget_folder)
        self.edit = QtWidgets.QPushButton(word("launcher.edit"))
        self.edit.clicked.connect(self.open_profile)
        self.remove = QtWidgets.QPushButton(word("launcher.remove"))
        self.remove.clicked.connect(self.remove_mod)
        self.found = QtWidgets.QPushButton(word("find.title"))
        self.found.clicked.connect(self.show_found)
        self.probe = QtWidgets.QPushButton(word("find.live_button"))
        self.probe.clicked.connect(self.check_live)
        for button in (self.folder, self.auto, self.found, self.edit, self.remove):
            line.addWidget(button)
        line.addStretch(1)
        box.addLayout(line)
        box.addWidget(self.probe, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        right.addWidget(card)

        line = QtWidgets.QHBoxLayout()
        self.power = QtWidgets.QPushButton(objectName="power")
        self.power.clicked.connect(self.toggle)
        self.play = QtWidgets.QPushButton(word("launcher.play"))
        self.play.setMinimumHeight(48)
        self.play.setMinimumWidth(130)
        self.play.clicked.connect(self.start_game)
        line.addWidget(self.power, 1)
        line.addWidget(self.play)
        right.addLayout(line)

        self.message = QtWidgets.QLabel(objectName="error")
        self.message.setWordWrap(True)
        right.addWidget(self.message)

        self.phone = QtWidgets.QFrame(objectName="card")
        line = QtWidgets.QHBoxLayout(self.phone)
        box = QtWidgets.QVBoxLayout()
        box.addWidget(QtWidgets.QLabel(word("launcher.phone_title"), objectName="section"))
        self.address = QtWidgets.QLabel(objectName="address")
        self.address.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source = QtWidgets.QLabel()
        self.source.setWordWrap(True)
        box.addWidget(self.address)
        box.addWidget(self.source)
        box.addStretch(1)
        self.pair = QtWidgets.QPushButton(word("launcher.pair"))
        self.pair.clicked.connect(lambda: PairPhone(self).exec())
        box.addWidget(self.pair, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        line.addLayout(box, 1)
        self.code = QrView()
        line.addWidget(self.code)
        right.addWidget(self.phone)

        self.wall = QtWidgets.QFrame(objectName="card")
        box = QtWidgets.QVBoxLayout(self.wall)
        self.wall_text = QtWidgets.QLabel()
        self.wall_text.setWordWrap(True)
        box.addWidget(self.wall_text)
        line = QtWidgets.QHBoxLayout()
        self.command = QtWidgets.QLineEdit(readOnly=True)
        copy = QtWidgets.QPushButton(word("launcher.copy"))
        copy.clicked.connect(lambda: QtGui.QGuiApplication.clipboard().setText(self.command.text()))
        line.addWidget(self.command, 1)
        line.addWidget(copy)
        box.addLayout(line)
        self.wall.hide()
        right.addWidget(self.wall)
        right.addStretch(1)

        self.control = QtWidgets.QCheckBox(word("launcher.control"))
        self.control.setToolTip(word("launcher.control_tip"))
        self.control.setChecked(self.config["control"])
        self.control.clicked.connect(self.set_control)
        column.addWidget(self.control)
        line = QtWidgets.QHBoxLayout()
        self.autostart = QtWidgets.QCheckBox(word("launcher.autostart"))
        self.autostart.clicked.connect(self.set_autostart)
        column.addWidget(self.autostart)
        line.addWidget(QtWidgets.QLabel(word("launcher.language")))
        self.language = QtWidgets.QComboBox()
        self.language.addItem(word("launcher.language_auto"), "")
        for code, name in texts.names().items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(self.config["language"])))
        self.language.activated.connect(lambda index: self.set_language(self.language.itemData(index)))
        line.addWidget(self.language)
        line.addStretch(1)
        line.addWidget(QtWidgets.QLabel(word("launcher.port")))
        self.port = QtWidgets.QSpinBox(minimum=1024, maximum=65535, value=self.config["port"])
        self.port.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.port.setFixedWidth(80)
        self.port.editingFinished.connect(self.set_port)
        line.addWidget(self.port)
        column.addLayout(line)
        note = QtWidgets.QLabel(word("launcher.may_close"), objectName="section")
        column.addWidget(note)
        fan = QtWidgets.QLabel(word("launcher.game_page", FAN_NOTICE, GAME_PAGE, SOURCE))
        fan.setWordWrap(True)
        fan.setOpenExternalLinks(True)
        column.addWidget(fan)

    # Список ігор

    def follow_files(self):
        """Нова гра з'являється у списку сама. Новий код діє лише в новому вікні, тож про нього кажемо словами."""
        if self.busy or QtWidgets.QApplication.activeModalWidget():
            return
        self.outdated = code_stamp() != self.source_seen
        if not self.outdated and profile_stamp() != self.seen:
            row = self.list.currentRow()
            entry = self.entries[row] if 0 <= row < len(self.entries) else None
            self.reload(entry.id if entry and not isinstance(entry, tuple) else None)

    def reload(self, chosen=None):
        self.seen = profile_stamp()
        self.profiles, self.broken = load_profiles()
        # Заголовок розділу і пояснення теж рядки списку, у entries їм відповідає None.
        order, self.entries = installs.ordered(self.profiles), []
        self.list.blockSignals(True)
        self.list.clear()
        index = None
        mods = [p for p in order if p.mod] + self.broken
        for title, part in ((word("launcher.official"), [p for p in order if not p.mod]), (word("launcher.mods"), mods)):
            self.note_row(title)
            for entry in part:
                if index is None or not isinstance(entry, tuple) and entry.id == chosen:
                    index = len(self.entries)
                self.list.addItem(self.game_row(entry))
                self.entries.append(entry)
        if not mods:
            self.note_row(word("launcher.no_mods"))
        index = 0 if index is None else index
        self.list.blockSignals(False)
        self.list.setCurrentRow(index)
        self.select(index)

    def note_row(self, text):
        item = QtWidgets.QListWidgetItem(text)
        item.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
        item.setForeground(QtGui.QColor("#9a917c"))
        self.list.addItem(item)
        self.entries.append(None)

    def game_row(self, entry):
        if isinstance(entry, tuple):
            return QtWidgets.QListWidgetItem(word("launcher.broken", entry[0].name))
        base = self.profiles.get(entry.base) if entry.mod else None
        about = ([word("launcher.based", base.name)] if base else []) + [", ".join(installs.abilities(entry))]
        return QtWidgets.QListWidgetItem(self.icon(entry), plain("\n".join([entry.name] + about)))

    def icon(self, profile):
        # Іконка береться з теки гри під час роботи, у проєкті її немає.
        folder = settings.game_folder(profile, self.config)
        if folder and profile["icon"] and (folder / profile["icon"]).is_file():
            icon = QtGui.QIcon(str(folder / profile["icon"]))
            if not icon.isNull():
                return icon
        return QtGui.QIcon(str(HERE / "icon.svg"))

    @property
    def profile(self):
        row = self.list.currentRow()
        entry = self.entries[row] if 0 <= row < len(self.entries) else None
        return entry if entry and not isinstance(entry, tuple) else None

    def select(self, row):
        self.error = ""
        self.checks += 1
        if not 0 <= row < len(self.entries) or self.entries[row] is None:
            return
        entry, profile = self.entries[row], self.profile
        self.install, self.can_play = None, False
        self.place.clear()
        self.speech_row.hide()
        self.probe.hide()
        self.found.setVisible(profile is not None and settings.game_folder(profile, self.config) is not None)
        if profile is None:
            self.title.setText(plain(entry[0].name))
            self.about.setText(word("launcher.not_loaded"))
            self.rows.setText(self.escape(entry[1]))
        else:
            self.title.setText(plain(profile.name))
            self.about.setText(plain(profile["description"]) if profile["description"] else "" if profile.builtin else word("launcher.mod_about"))
            self.rows.setText(word("launcher.checking"))
            folder = settings.game_folder(profile, self.config)
            if folder:
                self.install, self.can_play = installs.install_id(profile, folder), installs.playable(profile, folder)
            for other in installs.folders(profile, self.config):
                self.place.addItem(str(other), str(other))
                if folder and other.resolve() == folder.resolve():
                    self.place.setCurrentIndex(self.place.count() - 1)
            threading.Thread(target=self.check, args=(self.checks, profile, folder), daemon=True).start()
        self.about.setVisible(bool(self.about.text()))
        self.place.setVisible(self.place.count() > 1)
        user = profile is None and USER_DIR in entry[0].parents or profile is not None and not profile.builtin
        self.folder.setVisible(profile is not None)
        self.auto.setVisible(profile is not None and profile.id in self.config["folders"] and bool(profile["locate"]))
        self.edit.setVisible(user)
        self.remove.setVisible(user)
        self.refresh()

    def check(self, number, profile, folder):
        try:
            rows = describe(profile, folder)
        except Exception as error:  # чужий профіль не має зупиняти вікно
            rows = [(BAD, word("launcher.check"), str(error))]
        self.described.emit(number, rows)
        if folder and not profile.missing(folder):
            try:
                if live_check.unknown(profile, folder):
                    self.checkable.emit(number)
                key = (profile.id, str(folder), str(stamp(profile.archives(folder))))
                if key not in self.speeches:
                    self.speeches[key] = game_languages(folder, profile)
            except Exception:  # про зіпсовану гру вже сказано в рядках вище
                return
            usual, found = self.speeches[key]
            self.spoken.emit(number, usual or "", found)

    @staticmethod
    def escape(text):
        return plain(text).replace("&", "&amp;").replace("<", "&lt;")

    def on_described(self, number, rows):
        if number == self.checks:  # запізнілі перевірки пропускаємо
            self.rows.setText("<table cellpadding=3>%s</table>" % "".join(
                "<tr><td style='color:%s'>%s</td><td style='white-space:nowrap'>%s</td><td>%s</td></tr>"
                % (COLORS[state], MARKS[state], self.escape(title), self.escape(text)) for state, title, text in rows))

    def on_spoken(self, number, usual, found):
        """Показує лише мови, які справді є у файлах цієї гри."""
        if number != self.checks or len(found) < 2:
            return
        name = lambda code: word("launcher.lang_" + code) if "launcher.lang_" + code in texts.known[texts.SPARE] else code
        chosen = self.config["game_languages"].get(self.profile.id, "")
        self.speech.clear()
        self.speech.addItem(word("launcher.game_language_auto", name(usual)), "")
        for code in found:
            self.speech.addItem(name(code), code)
        self.speech.setCurrentIndex(max(0, self.speech.findData(chosen)))
        self.speech_row.show()

    # Стан служби

    def poll(self):
        while not self.closing:
            now, port = {}, self.config["port"]
            try:
                now["state"] = self.service.state() if self.service else "off"
                now["autostart"] = self.service.autostart() if self.service else False
                now["pid"] = self.service.pid() if self.service else 0
            except ServiceError as error:
                now.update(state="off", autostart=False, pid=0, problem=str(error))
            now["client"] = network.client_status(port)
            now["address"], subnet = network.lan()
            now["wall"] = network.firewall(port, subnet)
            now["port"] = port
            if now["state"] == "failed" and self.service:
                reason = self.service.last_message()
                if re.match(r"\w*(Error|Exception)\b", reason):
                    reason = word("launcher.client_error") + reason
                reason = reason or word("launcher.no_reason")
                now["problem"] = word("launcher.not_started", reason)
            if self.closing:
                return
            self.polled.emit(now)
            self.wake.wait(1.5)
            self.wake.clear()

    def on_poll(self, now):
        if now["port"] == self.config["port"]:
            self.now = now
            if now["client"] is None and "launcher.port_busy" in self.error:
                self.error = ""  # порт звільнили
            self.follow_files()
            self.refresh()

    def ours(self):
        """Чи відповідає на порту саме наша служба, а не клієнт із термінала."""
        client = self.now.get("client")
        return bool(client) and client["pid"] == self.now.get("pid")

    def refresh(self):
        self.control.setChecked(settings.load()["control"])
        self.control.setEnabled(self.profile is None or self.profile.switchable)
        now, profile = self.now, self.profile
        client, state = now.get("client"), now.get("state")
        running = state == "on"
        foreign = bool(client) and not self.ours()
        other = running and self.ours() and profile and client.get("install") != self.install
        text, enabled = word("launcher.book_on") if profile and profile.book_only else word("launcher.on"), profile is not None
        if self.service is None:
            text, enabled = word("launcher.no_service"), False
        elif not now:
            text, enabled = word("launcher.checking"), False
        elif self.busy:
            text, enabled = self.busy, False
        elif running and not client:
            text, enabled = word("launcher.starting"), True
        elif other:
            text = word("launcher.switch")
        elif running:
            text, enabled = word("launcher.off"), True
        elif foreign:
            text, enabled = word("launcher.in_terminal"), False
        self.power.setText(text)
        self.power.setEnabled(enabled)
        self.stops = running and not other
        self.power.setProperty("on", "true" if self.stops else "false")
        self.power.style().polish(self.power)

        problem = self.error or now.get("problem", "")
        if self.service is None:
            problem = word("launcher.run_terminal")
        elif foreign and not running:
            problem = word("launcher.port_client", now["port"], client["pid"])
        elif client is False and not running and not self.busy:
            problem = word("launcher.port_other", now["port"])
        if not problem and self.outdated:
            problem = word("launcher.updated")
        self.message.setText(plain(problem))
        self.message.setVisible(bool(problem))

        address = now.get("address")
        self.phone.setVisible(bool(client))
        if client:
            url = "http://%s:%d" % (address, now["port"]) if address else ""
            self.address.setText(url[7:] or word("launcher.no_network"))
            if url != getattr(self, "url", None):
                self.url = url
                self.code.show_text(url)
            reason = client["reason"] or word("launcher.reading")
            source = {"live": word("launcher.live"), "wait": word("launcher.paused", reason), "none": word("launcher.none_yet", reason)}
            saved = client.get("save") or {}
            source["save"] = word("launcher.from_save", saved.get("name", ""), reason)
            game = self.profiles.get(client["profile"])
            if game and not game.live:
                source["save"] = word("launcher.from_save_only", saved.get("name", ""))
            if game and game.book_only:
                source["none"] = word("launcher.book_files")
            self.source.setText(word("launcher.summary", game.name if game else client["profile"], source.get(client["source"], client["source"]), client["phones"]))
        wall = now.get("wall")
        self.wall.setVisible(bool(wall))
        if wall:
            self.wall_text.setText(plain(wall[0]))
            if self.command.text() != wall[1]:
                self.command.setText(wall[1])

        self.play.setEnabled(self.can_play)
        self.play.setToolTip(word("launcher.play_steam") if self.can_play else word("launcher.play_book") if profile and profile.book_only
                             else word("launcher.play_unknown"))
        self.autostart.setEnabled(self.service is not None and bool(now) and not self.busy)
        if not self.busy:
            self.autostart.setChecked(bool(now.get("autostart")))

    # Дії. systemctl може думати кілька секунд, тому все йде у фоні.

    def work(self, label, job):
        self.busy, self.error = label, ""
        self.refresh()

        def run():
            error = ""
            try:
                job()
            except (ServiceError, OSError) as problem:
                error = str(problem)
            self.finished.emit(error)
        threading.Thread(target=run, daemon=True).start()

    def on_finished(self, error):
        self.busy, self.error = "", error
        self.now = dict(self.now, state="busy") if not error else self.now
        self.refresh()
        self.wake.set()

    def fail(self, text):
        self.error = text
        self.refresh()

    def store(self, change=settings.change, *args, **fields):
        # Налаштування міняє ще й апка на телефоні, тому щоразу беремо їх із файлу, а не зі старої копії.
        try:
            self.config = change(*args, **fields)
            return True
        except OSError as error:
            self.fail(word("launcher.settings_failed", error))
            return False

    def toggle(self):
        if self.stops:
            self.work(word("launcher.stopping"), self.service.stop)
            return
        profile = self.profile
        folder = settings.game_folder(profile, self.config)
        if folder is None:
            self.fail(word("launcher.not_found"))
            return
        missing = profile.missing(folder)
        if missing:
            self.fail(word("launcher.folder_lacks", folder, missing))
            return
        if self.store(profile=profile.id):
            self.work(word("launcher.turning_on"), lambda: self.start_service(self.config["port"]))

    def start_service(self, port):
        if self.service.state() != "on" and network.client_status(port) is not None:
            raise ServiceError(msg("launcher.port_busy", port))
        self.service.start()
        for _ in range(60):  # перше читання файлів гри займає кілька секунд
            if network.client_status(port) or self.service.state() not in ("on", "busy"):
                break
            time.sleep(0.5)

    def start_game(self):
        profile = self.profile
        try:
            installs.play(profile, settings.game_folder(profile, self.config))
        except installs.PlayError as error:
            self.fail(word("launcher.play_failed", error))

    def set_autostart(self, on):
        if on and not self.store():
            return
        self.work(word("launcher.saving"), lambda: self.service.set_autostart(on))

    def set_control(self, on):
        if not self.store(control=on):
            self.control.setChecked(not on)

    def set_language(self, code):
        if code != self.config["language"] and self.store(language=code):
            texts.use(code)
            self.renewed.emit()

    def set_speech(self, code):
        profile = self.profile
        if code == self.config["game_languages"].get(profile.id, "") or not self.store(settings.pick_language, profile.id, code):
            return
        client = self.now.get("client") or {}
        if self.service and self.stops and client.get("install") == self.install:
            self.work(word("launcher.language_switching"), lambda: self.start_service(self.config["port"]))

    def set_port(self):
        port = self.port.value()
        if port == self.config["port"]:
            return
        self.now = {}
        if self.store(port=port):
            if self.service and self.stops:
                self.work(word("launcher.port_switching"), lambda: self.start_service(port))
            else:
                self.refresh()
        self.wake.set()

    def pick_folder(self):
        profile = self.profile
        start = settings.game_folder(profile, self.config) or Path.home()
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, word("launcher.folder_title"), str(start))
        if not folder:
            return
        missing = profile.missing(folder)
        if missing:
            self.fail(word("launcher.not_game", missing))
            return
        self.use_folder(folder)

    def use_folder(self, folder):
        name = self.profile.id
        self.store(settings.pick_folder, name, folder)
        self.reload(name)

    def forget_folder(self):
        name = self.profile.id
        self.store(settings.forget_folder, name)
        self.reload(name)

    def share_client(self):
        try:
            path = share.make()
        except (share.ShareError, OSError) as error:
            self.fail(word("pc.archive_failed", error))
            return
        ask = QtWidgets.QMessageBox(self)
        ask.setWindowTitle(word("launcher.share"))
        ask.setText(word("launcher.archive_ready", "%.1f" % (path.stat().st_size / 1e6)))
        ask.setInformativeText(word("launcher.archive_about", path))
        show = ask.addButton(word("launcher.show_folder"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        ask.addButton(word("launcher.close"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
        ask.exec()
        if ask.clickedButton() is show:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path.parent)))

    def add_mod(self):
        self.open_finder()

    def show_found(self):
        profile = self.profile
        self.open_finder(profile, settings.game_folder(profile, self.config))

    def open_finder(self, profile=None, folder=None):
        dialog = FindMod(self, self.profiles, self.config, profile, folder)
        dialog.exec()
        if not dialog.saved:
            return
        name, folder, language = dialog.saved
        if self.store(settings.pick_folder, name, folder):
            self.store(settings.pick_language, name, language)
        self.reload(name)
        self.renew()

    def check_live(self):
        profile = self.profile
        dialog = CheckLive(self, profile, settings.game_folder(profile, self.config))
        dialog.exec()
        if dialog.enabled:
            self.reload(profile.id)
            self.renew()

    def renew(self):
        """Якщо PDA зараз показує саме цей мод, служба має прочитати його наново."""
        client = self.now.get("client") or {}
        if self.service and self.stops and client.get("install") == self.install:
            self.work(word("launcher.turning_on"), lambda: self.start_service(self.config["port"]))

    def profile_path(self):
        entry = self.entries[self.list.currentRow()]
        return entry[0] if isinstance(entry, tuple) else entry.path

    def open_profile(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.profile_path())))

    def remove_mod(self):
        path, profile = self.profile_path(), self.profile
        client = self.now.get("client")
        if profile and client and client["profile"] == profile.id:
            self.fail(word("launcher.mod_busy"))
            return
        target = USER_DIR / "removed" / ("%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), path.name))
        ask = QtWidgets.QMessageBox(self)
        ask.setWindowTitle(word("launcher.remove"))
        ask.setText(word("launcher.remove_ask", profile.name if profile else path.name))
        ask.setInformativeText(word("launcher.remove_about", target))
        yes = ask.addButton(word("launcher.remove_yes"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        ask.addButton(word("launcher.cancel"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
        ask.exec()
        if ask.clickedButton() is not yes:
            return
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            path.rename(target)
        except OSError as error:
            self.fail(word("launcher.failed", error))
            return
        if profile:
            active = settings.load()["profile"]
            self.store(settings.forget_folder, profile.id, everything=True, profile="soc" if active == profile.id else active)
        self.reload("soc")

    def closeEvent(self, event):
        self.closing = True
        self.wake.set()
        event.accept()


class PairPhone(QtWidgets.QDialog):
    """Код для апки на телефоні. Діє дві хвилини й лише один раз."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(word("launcher.pair"))
        self.setMinimumWidth(420)
        box = QtWidgets.QVBoxLayout(self)
        self.text = QtWidgets.QLabel()
        self.text.setWordWrap(True)
        self.number = QtWidgets.QLabel(objectName="code", alignment=QtCore.Qt.AlignmentFlag.AlignCenter)
        self.known = QtWidgets.QLabel()
        self.known.setWordWrap(True)
        for label in (self.text, self.number, self.known):
            box.addWidget(label)
        line = QtWidgets.QHBoxLayout()
        self.forget = QtWidgets.QPushButton(word("launcher.unpair"))
        self.forget.setAutoDefault(False)
        self.forget.clicked.connect(pairing.forget_phones)
        self.again = QtWidgets.QPushButton(word("launcher.new_code"))
        self.again.setAutoDefault(False)
        self.again.clicked.connect(self.renew)
        close = QtWidgets.QPushButton(word("launcher.close"))
        close.clicked.connect(self.accept)
        line.addWidget(self.forget)
        line.addStretch(1)
        line.addWidget(self.again)
        line.addWidget(close)
        box.addLayout(line)
        self.renew()
        self.timer = QtCore.QTimer(self, interval=500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.finished.connect(lambda _code: pairing.drop_code())

    def renew(self):
        self.before = set(pairing.phones())
        try:
            self.code = pairing.new_code()
        except OSError as error:
            self.code = ""
            self.text.setText(word("launcher.code_failed", error))
        self.until = time.monotonic() + pairing.LIFETIME
        self.tick()

    def tick(self):
        phones = pairing.phones()
        left = int(self.until - time.monotonic())
        waits = bool(self.code) and left > 0 and pairing.code_waits()
        if set(phones) - self.before:
            self.text.setText(word("launcher.paired"))
        elif waits:
            self.text.setText(word("launcher.code_about", "%d:%02d" % divmod(left, 60)))
        elif self.code:
            self.text.setText(word("launcher.code_old"))
        self.number.setText("%s %s" % (self.code[:3], self.code[3:]) if waits else "")
        self.again.setVisible(not waits)
        self.known.setText(word("launcher.phones", ", ".join(p.get("name", "") for p in phones.values())) if phones else "")
        self.forget.setVisible(bool(phones))


def install_shortcut():
    """Ярлик у меню програм; нічого не запускає автоматично.

    Запускає той самий Python, що й зараз: PySide6 може стояти лише в ньому (venv)."""
    path = Path.home() / ".local/share/applications/stalker-pda.desktop"

    def quoted(text):
        for char in '\\"`$':
            text = text.replace(char, "\\" + char)
        return '"%s"' % text.replace("\\", "\\\\").replace("%", "%%")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[Desktop Entry]\nType=Application\nName=STALKER PDA\nComment=Your phone as a S.T.A.L.K.E.R. PDA\n"
                    "Exec=%s %s\nIcon=%s\nTerminal=false\nCategories=Game;\nStartupWMClass=stalker-pda\n"
                    % (quoted(sys.executable or "python3"), quoted(str(HERE / "launcher.py")), HERE / "icon.svg"), "utf-8")
    show(word("launcher.shortcut", path))


def main():
    if "--install-shortcut" in sys.argv:
        texts.use(settings.load()["language"])
        install_shortcut()
        return
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("stalker-pda")
    app.setDesktopFileName("stalker-pda")
    app.setWindowIcon(QtGui.QIcon(str(HERE / "icon.svg")))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    texts.use(settings.load()["language"])
    windows = []

    def open_window():
        window = Launcher(control())
        window.renewed.connect(open_window)
        if windows:
            window.setGeometry(windows[-1].geometry())
        window.show()
        for old in windows[-1:]:
            old.closing = True
            old.wake.set()
            old.hide()
        windows.append(window)
    open_window()
    code = app.exec()
    os._exit(code)  # фонові потоки могли б звернутися до вже знищеного вікна


if __name__ == "__main__":
    main()
