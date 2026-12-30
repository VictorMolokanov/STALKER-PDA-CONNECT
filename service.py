"""Керування службою PDA. Служба живе окремо від вікна лаунчера.

Для іншої системи досить додати клас із тими самими методами й повернути його з control().
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from texts import msg

NAME = "stalker-pda.service"
CLIENT = Path(__file__).resolve().parent / "pc_client.py"


class ServiceError(Exception):
    pass


class Systemd:
    def __init__(self):
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.unit = config / "systemd/user" / NAME

    def _run(self, *args, check=True):
        try:
            done = subprocess.run(("systemctl", "--user") + args, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as error:
            raise ServiceError(msg("pc.systemctl_silent", error)) from error
        if check and done.returncode:
            raise ServiceError(done.stderr.strip() or msg("pc.systemctl_code", done.returncode))
        return done.stdout.strip()

    def _show(self, *names):
        text = self._run("show", NAME, *("-p" + n for n in names))
        return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)

    def state(self):
        """on, off, failed або busy (вмикається чи вимикається)."""
        value = self._show("ActiveState").get("ActiveState")
        return {"active": "on", "failed": "failed", "activating": "busy", "deactivating": "busy"}.get(value, "off")

    def pid(self):
        return int(self._show("MainPID").get("MainPID") or 0)

    def install(self):
        def quoted(path):
            return '"%s"' % str(path).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
        python = shutil.which("python3") or sys.executable
        # Служба має бачити ті самі налаштування, що й вікно.
        data = os.environ.get("XDG_DATA_HOME")
        places = ["Environment=" + quoted("XDG_DATA_HOME=" + data)] if data else []
        text = "\n".join((
            "# Created by the STALKER PDA launcher", "[Unit]", "Description=STALKER PDA: game data for the phone", "",
            "[Service]", "Environment=PYTHONUNBUFFERED=1", *places,
            "ExecStart=%s %s --from-launcher" % (quoted(python), quoted(CLIENT)), "",
            "[Install]", "WantedBy=default.target", ""))
        if "/transient/" in self._show("FragmentPath").get("FragmentPath", ""):
            self._run("stop", NAME)  # служба, запущена до появи лаунчера
        if not self.unit.is_file() or self.unit.read_text("utf-8") != text:
            self.unit.parent.mkdir(parents=True, exist_ok=True)
            self.unit.write_text(text, "utf-8")
        self._run("daemon-reload")

    def start(self):
        self.install()
        self._run("restart", NAME)

    def stop(self):
        self._run("stop", NAME)
        self._run("reset-failed", NAME, check=False)

    def autostart(self):
        return self._run("is-enabled", NAME, check=False) == "enabled"

    def set_autostart(self, on):
        if on:
            running = self.state() == "on"
            self.install()
            self._run("enable", NAME)
            if running and self.state() != "on":
                self._run("start", NAME)
        else:
            self._run("disable", NAME)

    def last_message(self):
        try:
            done = subprocess.run(["journalctl", "--user", "-u", NAME, "-n", "15", "-o", "cat", "--no-pager",
                                   "_COMM=python3"], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return ""
        lines = [line for line in done.stdout.splitlines() if line.strip()]
        return lines[-1] if lines else ""


def control():
    """Об'єкт керування службою або None, якщо ця система ще не підтримується."""
    if sys.platform.startswith("linux") and shutil.which("systemctl"):
        return Systemd()
    return None
