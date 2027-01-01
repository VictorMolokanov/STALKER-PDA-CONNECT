# STALKER PDA Connect

[Українською](README.md), with more detail

Your phone becomes the PDA from S.T.A.L.K.E.R.: map, tasks, journal, contacts and encyclopedia. The data comes from the game on your computer and the look is built from the game's own files. Nothing in the game folder is changed.

**Free fan project. Not an official GSC Game World product and not affiliated with the company.** There are no game assets here: you need your own copy of the game. [Official game page on Steam](https://store.steampowered.com/app/4500/).

## What works

| Game | Encyclopedia and maps | Saves | Live data | Changing the active task from the phone |
| --- | --- | --- | --- | --- |
| Shadow of Chernobyl 1.0006 (Steam) | yes | yes | yes | yes, tested in the game |
| Clear Sky 1.5.10 (Steam) | yes | yes | yes | present, not yet tried in the game |
| Call of Pripyat 1.6.02 (Steam) | yes | yes | yes | yes, tested in the game |
| Chronicles of Pripyat 4.26 IX-Ray | yes | no | no | no |
| Other mods | whatever is found in the mod's files | if the format is the same | if `xrGame.dll` is unchanged or passes the check | only with an unchanged `xrGame.dll` |

The launcher and live data work on Linux, the game may run through Proton. For Windows there is only a builder that packs Shadow of Chernobyl for the app.

**Not there yet:** live data and the full launcher on Windows; Anomaly, Lost Alpha and other mods with their own engine; encryption. Data travels over your home network in the clear and viewing needs no password, so use it only in your own network.

**Not tested:** the builder on real Windows (only in Wine); the live data check for mods with a changed `xrGame.dll` in a running game; the "Check files" button on a real phone; other editions of the games.

## Installation

The current version is **0.1.1**. Ready files are on the [releases page](https://github.com/VictorMolokanov/STALKER-PDA-CONNECT/releases). Their SHA-256 sums are in `SHA256SUMS.txt`.

**Linux.** Download and extract `stalker-pda-client-0.1.1-linux.zip`. You need Python 3.8+ and PySide6. In the program folder:

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python launcher.py
```

The separate `.venv` is needed because Debian, Ubuntu, Fedora and others do not let pip change the system Python. On Debian and Ubuntu you may need the `python3-venv` package first. On Arch none of this is needed: install the `pyside6` package and run `python3 launcher.py`.

To open the launcher from the application menu, run `.venv/bin/python launcher.py --install-shortcut` once (on Arch `python3 launcher.py --install-shortcut`). The shortcut remembers this Python and this folder; if you move them, create it again.

Choose the game, turn the PDA on, then open the shown address on the phone or scan the QR code. Without a window: `python3 pc_client.py`. If the page does not open, the firewall blocks port 8765; for ufw: `sudo ufw allow from 192.168.0.0/16 to any port 8765 proto tcp`.

**Android 8 or newer.** Open `http://ADDRESS:8765/app` on the phone and install the app, or take `stalker-pda-0.1.apk` from the release. The app finds the computer itself, saves the chosen game and then works without the computer. The app has not changed since version 0.1: if it is already on your phone, there is no need to install it again, just update the client.

**Windows 10 or 11.** Extract `stalker-pda-windows-0.1.1.zip` and open `START-PDA.bat`. Python is already inside.

## Reading and writing game memory

The client only reads the memory of the game. The one exception is changing the active task: it is off by default, works only in the known game versions, in single player and for an open task. While it is on, anyone in your network can do it from the page. The code is in `task_switch.py`.

## Adding a mod

Press "Add a mod" in the launcher and choose the folder with `bin` and `fsgame.ltx`. The program looks for the base game, engine, archives, languages, maps, PDA windows, tasks, people and articles, and shows what it found and what it did not. Files are only read, no code from the mod is run. "Copy the report" gives a text without paths of your computer, good for a bug report. Without a window: `python3 mod_finder.py FOLDER`. A profile is a JSON file that can be corrected by hand, the fields are described in the Ukrainian README.

## Adding a language

Copy `lang/en.json` to a file named after the language code, for example `lang/pl.json`, translate the values and put the language's own name in `_name`. Keep `{0}`, `{1}`. Missing lines are shown in English. No code changes are needed. The texts of the game itself are not translated: the languages found in its files can be chosen in the launcher.

## Building

- App: JDK 17-21 and Android SDK 34, then `cd android && ./gradlew assembleRelease`. The `STALKER_PDA_SIGNING` variable points to a file with `store`, `password` and `alias` lines; never keep the key in the project. Copy the result to `dist/stalker-pda.apk`.
- Linux archive: `python3 share.py`.
- Windows archive: `python3 windows_archive.py python-3.13.17-embed-amd64.zip SHA256`, with the embeddable Python from python.org and its checksum.
- Tests: `python3 -m unittest`. Tests that need an installed game are skipped without it.

## Structure

- `pc_client.py` watches the game and serves everything over HTTP, `launcher.py` is the window.
- `save_*.py` read saves, `live_*.py` read the memory of a running game, `game_files.py` and `ixray.py` read archives and configs.
- `pda_*.py` build the PDA of each game, `phone/` is the page that draws it, `android/` is the app.
- `profiles/` describe the games, `mod_finder.py` recognises mods, `lang/` holds the program's texts.

## Licence

[AGPL-3.0](LICENSE). Third-party parts are listed in [THIRD-PARTY.md](THIRD-PARTY.md). How to take part: [CONTRIBUTING.md](CONTRIBUTING.md). S.T.A.L.K.E.R. and all its materials belong to their owners and are not covered by this licence.
