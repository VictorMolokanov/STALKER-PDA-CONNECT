"""Де на Windows шукати Steam і GOG. Реєстр і диски лише читаються."""
import os
from pathlib import Path

try:
    import winreg
except ImportError:  # не Windows
    winreg = None

STEAM_FOLDERS = ("Program Files (x86)/Steam", "Program Files/Steam", "Steam", "SteamLibrary", "Games/Steam", "Games/SteamLibrary")
GOG_GAMES = (r"SOFTWARE\WOW6432Node\GOG.com\Games", r"SOFTWARE\GOG.com\Games")


def value(root, key, name, registry=None):
    """Текст із реєстру або None."""
    registry = registry or winreg
    if registry is None:
        return None
    try:
        with registry.OpenKey(getattr(registry, root), key) as opened:
            found = registry.QueryValueEx(opened, name)[0]
        return found if isinstance(found, str) and found.strip() else None
    except OSError:
        return None


def drives():
    """Лише сталі диски: опитування флешок і мережевих може тривати довго."""
    if os.name != "nt":
        return []
    import ctypes
    kernel = ctypes.windll.kernel32
    names = ["%s:/" % letter for letter in "CDEFGHIJKLMNOPQRSTUVWXYZAB"]
    return [Path(name) for name in names if kernel.GetDriveTypeW(name.replace("/", "\\")) == 3]


def steam_roots(registry=None, disks=None):
    """Теки, де може бути Steam або його бібліотека."""
    found = [value("HKEY_CURRENT_USER", r"SOFTWARE\Valve\Steam", "SteamPath", registry),
             value("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath", registry)]
    roots = [Path(folder) for folder in found if folder]
    return roots + [disk / name for disk in (drives() if disks is None else disks) for name in STEAM_FOLDERS]


def gog_folders(registry=None):
    """Теки всіх ігор GOG. Яка з них потрібна, вирішує профіль за своїми файлами."""
    registry = registry or winreg
    folders = []
    if registry is None:
        return folders
    for games in GOG_GAMES:
        try:
            with registry.OpenKey(registry.HKEY_LOCAL_MACHINE, games) as opened:
                names = [registry.EnumKey(opened, i) for i in range(registry.QueryInfoKey(opened)[0])]
        except OSError:
            continue
        for name in names:
            folder = value("HKEY_LOCAL_MACHINE", games + "\\" + name, "path", registry)
            if folder:
                folders.append(Path(folder))
    return folders
