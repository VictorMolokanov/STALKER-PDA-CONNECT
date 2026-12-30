"""Вікна лаунчера для модів: «Що знайдено» і перевірка живих даних."""
import json
import shutil
import sys
import threading
import time
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

import installs
import live_check
import mod_finder
import texts
from profiles import USER_DIR, ProfileError, create_mod, write_json
from texts import plain, word

HERE = Path(__file__).resolve().parent
COLORS = {mod_finder.FOUND: "#8fbf4d", mod_finder.BASE: "#c9bfa8", mod_finder.NONE: "#e7a80c", mod_finder.ERROR: "#e0694f"}
KEPT = ("memory", "steam_appid", "locate", "icon")  # цього пошук не знає, тож зі старого профілю не губимо


class FindMod(QtWidgets.QDialog):
    """Шукає вміст мода окремим процесом: зіпсований мод не зупинить вікно, а пошук можна перервати."""
    listed = QtCore.Signal(list)

    def __init__(self, parent, profiles, config, profile=None, folder=None):
        super().__init__(parent)
        self.profiles, self.config, self.profile = profiles, config, profile
        self.report, self.process, self.buffer = None, None, b""
        self.saved = None  # (id профілю, тека, мова) після збереження
        self.setWindowTitle(word("find.title") if profile else word("launcher.add_mod"))
        self.resize(820, 600)
        box = QtWidgets.QVBoxLayout(self)

        line = QtWidgets.QHBoxLayout()
        self.folder = QtWidgets.QLineEdit(str(folder or ""), readOnly=True)
        self.pick = QtWidgets.QPushButton(word("find.pick"), autoDefault=False)
        self.pick.clicked.connect(self.choose)
        line.addWidget(self.folder, 1)
        line.addWidget(self.pick)
        box.addLayout(line)
        self.steam = QtWidgets.QComboBox()
        self.steam.activated.connect(lambda index: index and self.start(self.steam.itemData(index)))
        self.steam.hide()
        box.addWidget(self.steam)

        self.status = QtWidgets.QLabel(word("find.intro"))
        self.status.setWordWrap(True)
        self.status.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        box.addWidget(self.status)
        line = QtWidgets.QHBoxLayout()
        self.bar = QtWidgets.QProgressBar(minimum=0, maximum=0, textVisible=False)
        self.halt = QtWidgets.QPushButton(word("find.stop"), autoDefault=False)
        self.halt.clicked.connect(self.stop)
        line.addWidget(self.bar, 1)
        line.addWidget(self.halt)
        box.addLayout(line)

        self.form = QtWidgets.QWidget()
        form = QtWidgets.QHBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        self.name = QtWidgets.QLineEdit(maxLength=80)
        self.name.setText(plain(profile.name) if profile else "")
        self.named = bool(profile)
        self.name.textEdited.connect(lambda _text: setattr(self, "named", True))
        self.name.textChanged.connect(lambda _text: self.refresh())
        self.base = QtWidgets.QComboBox()
        self.base.addItem(word("find.base_auto"), "")
        for number in mod_finder.BASES:
            if number in profiles:
                self.base.addItem(plain(profiles[number].name), number)
        self.base.activated.connect(lambda _index: self.start(self.folder.text(), self.base.currentData()))
        self.language = QtWidgets.QComboBox()
        for title, field, share in (("find.name", self.name, 2), ("find.base_label", self.base, 1), ("find.language", self.language, 1)):
            column = QtWidgets.QVBoxLayout()
            column.addWidget(QtWidgets.QLabel(word(title), objectName="section"))
            column.addWidget(field)
            form.addLayout(column, share)
        box.addWidget(self.form)

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([word("find.h_part"), word("find.h_state"), word("find.h_text"), word("find.h_file")])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.table.setShowGrid(False)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        for column in (2, 3):
            head.setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeMode.Stretch)
        box.addWidget(self.table, 1)

        line = QtWidgets.QHBoxLayout()
        self.copy = QtWidgets.QPushButton(word("find.copy"), autoDefault=False)
        self.copy.clicked.connect(self.copy_report)
        self.close_button = QtWidgets.QPushButton(word("launcher.close" if profile and profile.builtin else "find.cancel"), autoDefault=False)
        self.close_button.clicked.connect(self.reject)
        self.accept_button = QtWidgets.QPushButton(word("find.save" if profile else "find.add"), autoDefault=False)
        self.accept_button.clicked.connect(self.keep)
        self.accept_button.setVisible(profile is None or not profile.builtin)
        line.addWidget(self.copy)
        line.addStretch(1)
        line.addWidget(self.close_button)
        line.addWidget(self.accept_button)
        box.addLayout(line)

        self.finished.connect(lambda _code: self.stop())
        self.listed.connect(self.on_listed)
        self.refresh()
        if folder:
            base = profile.base if profile and not profile.builtin and profile.base in mod_finder.BASES else ""
            self.base.setCurrentIndex(max(0, self.base.findData(base)))
            self.start(folder, base)
        elif profile is None:
            threading.Thread(target=self.search_steam, daemon=True).start()

    # Тека

    def search_steam(self):
        known = [f for folders in self.config["installs"].values() for f in folders] + list(self.config["folders"].values())
        try:
            found = [str(f) for f in mod_finder.candidates(self.profiles, known)]
        except OSError:
            found = []
        try:
            self.listed.emit(found)
        except RuntimeError:  # вікно вже закрито
            pass

    def on_listed(self, found):
        """Лише показуємо: без вибору людини нічого не додається."""
        if found:
            self.steam.addItem(word("find.steam_pick"), "")
            for folder in found:
                self.steam.addItem("%s: %s" % (word("find.steam"), folder), folder)
            self.steam.show()

    def choose(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, word("find.folder_title"), self.folder.text() or str(Path.home()))
        if folder:
            self.base.setCurrentIndex(0)
            self.start(folder)

    # Пошук

    def start(self, folder, base=""):
        if not folder:
            return
        self.stop()
        self.folder.setText(str(folder))
        self.report, self.buffer = None, b""
        self.table.setRowCount(0)
        self.language.clear()
        command = [sys.executable, str(HERE / "mod_finder.py"), str(folder), "--json", "--speech", texts.current] + (["--base", base] if base else [])
        if shutil.which("nice"):
            command = ["nice", "-n", "15"] + command
        process = self.process = QtCore.QProcess(self)
        process.readyReadStandardOutput.connect(lambda: self.on_output(process))
        process.finished.connect(lambda *_: self.on_finished(process))
        process.errorOccurred.connect(lambda _error: self.on_finished(process))
        self.status.setText("")
        process.start(command[0], command[1:])
        self.refresh()

    def stop(self):
        process, self.process = self.process, None
        if process is not None:
            process.kill()
            process.waitForFinished(2000)
            self.status.setText(word("find.stopped"))
            self.refresh()

    def on_output(self, process):
        if process is not self.process:
            return
        self.buffer += bytes(process.readAllStandardOutput())
        *lines, self.buffer = self.buffer.split(b"\n")
        for line in lines:
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if "step" in data:
                self.status.setText(data["step"] + "…")
            elif "report" in data:
                self.show_report(data["report"])

    def on_finished(self, process):
        if process is not self.process:
            return
        self.on_output(process)
        self.process = None
        if self.report is None:
            last = bytes(process.readAllStandardError()).decode("utf-8", "replace").strip().splitlines()
            self.status.setText(word("find.crashed", last[-1] if last else process.errorString()))
        self.refresh()

    def show_report(self, report):
        self.report = report
        self.folder.setText(report["folder"])
        if not self.named:
            self.name.setText(report["name"])
        self.table.setRowCount(len(report["rows"]))
        for row, (part, state, text, file) in enumerate(report["rows"]):
            for column, value in enumerate((part, word(mod_finder.STATES[state]), text, file)):
                item = QtWidgets.QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 1:
                    item.setForeground(QtGui.QColor(COLORS[state]))
                self.table.setItem(row, column, item)
        self.table.resizeRowsToContents()
        for code in report["languages"]:
            self.language.addItem(mod_finder.language_name(code), code)
        chosen = self.config["game_languages"].get(self.profile.id, "") if self.profile else ""
        self.language.setCurrentIndex(max(0, self.language.findData(chosen)))
        words = word("find.unusable") if report["profile"] is None else word("find.done") if self.profile else word("find.ready")
        owner = self.owner(report["folder"])
        self.status.setText(" ".join([words] + ([word("find.taken", owner.name)] if owner else [])))
        self.refresh()

    def owner(self, folder):
        """Чия це тека, якщо вона вже є у списку."""
        place = Path(folder).resolve()
        others = [p for p in self.profiles.values() if self.profile is None or p.id != self.profile.id]
        return next((p for p in others if any(f.resolve() == place for f in installs.folders(p, self.config))), None)

    def refresh(self):
        busy, ready = self.process is not None, bool(self.report)
        self.bar.setVisible(busy)
        self.halt.setVisible(busy)
        self.pick.setEnabled(not busy)
        self.steam.setEnabled(not busy)
        self.form.setVisible(ready and not busy and bool(self.report["base"]))
        self.table.setVisible(ready)
        self.copy.setEnabled(ready)
        self.accept_button.setEnabled(ready and not busy and self.report["profile"] is not None and bool(self.name.text().strip()))

    # Дії

    def copy_report(self):
        QtGui.QGuiApplication.clipboard().setText(self.report["text"])
        self.status.setText(word("find.copied"))

    def keep(self):
        data, language = self.report["profile"], self.language.currentData() or ""
        try:
            if self.profile is None:
                number = create_mod(self.name.text(), data)
            else:
                number = self.profile.id
                self.rewrite(dict(data, id=number, name=self.name.text().strip()))
        except (ProfileError, OSError, ValueError) as error:
            self.status.setText(word("find.save_failed", error))
            return
        self.saved = number, self.report["folder"], language
        self.accept()

    def rewrite(self, data):
        """Попередній профіль лишається в теці removed: у ньому могло бути вписане вручну."""
        path = self.profile.path
        before = json.loads(path.read_text("utf-8"))
        write_json(USER_DIR / "removed" / ("%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), path.name)), before)
        kept = {k: before[k] for k in KEPT if before.get(k)}
        write_json(path, dict(data, **kept))


class CheckLive(QtWidgets.QDialog):
    """Порівнює пам'ять запущеної гри зі свіжим збереженням. Живі дані вмикає лише повний збіг."""
    answered = QtCore.Signal(str, bool)

    def __init__(self, parent, profile, folder):
        super().__init__(parent)
        self.profile, self.game, self.enabled = profile, folder, False
        self.setWindowTitle(word("find.live_title"))
        self.setFixedWidth(560)
        box = QtWidgets.QVBoxLayout(self)
        about = QtWidgets.QLabel(word("find.live_about"))
        self.result = QtWidgets.QLabel()
        for label in (about, self.result):
            label.setWordWrap(True)
            box.addWidget(label)
        line = QtWidgets.QHBoxLayout()
        line.addStretch(1)
        close = QtWidgets.QPushButton(word("launcher.close"), autoDefault=False)
        close.clicked.connect(self.accept)
        self.go = QtWidgets.QPushButton(word("find.live_check"), autoDefault=False)
        self.go.clicked.connect(self.check)
        line.addWidget(close)
        line.addWidget(self.go)
        box.addLayout(line)
        self.answered.connect(self.on_answer)
        self.say(about, about.text())

    def say(self, label, text):
        """Рядки з перенесенням Qt сам обрізає, тому висоту рахуємо для справжньої ширини."""
        edges = self.layout().contentsMargins()
        label.setText(text)
        label.ensurePolished()
        label.setFixedHeight(label.heightForWidth(self.width() - edges.left() - edges.right()))
        self.adjustSize()

    def check(self):
        self.go.setEnabled(False)
        self.say(self.result, word("find.live_wait"))
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        good = False
        try:
            known, rows = live_check.probe(self.profile, self.game)
            fit, unfit = (", ".join(plain(name) for name, ok in rows if ok is wanted) or word("find.nothing") for wanted in (True, False))
            if known:
                live_check.remember(self.profile, self.game, known)
                good, text = True, word("find.live_good", fit)
            else:
                text = word("find.live_bad", fit, unfit)
        except (live_check.CheckError, ProfileError, OSError, ValueError) as error:
            text = plain(error)
        try:
            self.answered.emit(text, good)
        except RuntimeError:  # вікно вже закрито
            pass

    def on_answer(self, text, good):
        self.enabled = self.enabled or good
        self.say(self.result, text)
        self.go.setEnabled(not good)
