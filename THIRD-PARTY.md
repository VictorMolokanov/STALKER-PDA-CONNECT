# Сторонні частини / Third-party parts

Код проєкту має ліцензію AGPL-3.0 (файл `LICENSE`). The project code is licensed under AGPL-3.0 (see `LICENSE`).

| Частина / Part | Де / Where | Ліцензія / Licence |
| --- | --- | --- |
| [PySide6, Qt](https://doc.qt.io/qtforpython-6/) | лаунчер, встановлюється окремо / launcher, installed separately | LGPL-3.0 |
| [Python 3.13 (embeddable)](https://www.python.org/) | лише `stalker-pda-windows-0.1.1.zip`, тека `python/` / only in the Windows archive | PSF License 2.0, `python/LICENSE.txt` |
| OpenSSL 3, Expat, libmpdec, libffi, bzip2, zlib, liblzma, SQLite, Microsoft Visual C++ runtime | усередині цього Python / inside that Python | `licenses/Apache-2.0.txt`, `licenses/Expat.txt`, `licenses/libmpdec.txt`; libffi, bzip2 і Microsoft: `python/LICENSE.txt`; zlib: zlib License; liblzma, SQLite: Public Domain. [Перелік Python / Python's list](https://docs.python.org/3.13/license.html) |
| [Kotlin standard library](https://github.com/JetBrains/kotlin) | усередині апки / inside the app | Apache-2.0, `licenses/Apache-2.0.txt` |
| [Gradle Wrapper 8.7](https://github.com/gradle/gradle) | `android/gradlew*`, `android/gradle/wrapper/` | Apache-2.0, `licenses/Apache-2.0.txt` |
| [JUnit 4](https://github.com/junit-team/junit4), [JSON-java](https://github.com/stleary/JSON-java) | лише тести апки, завантажує Gradle / app tests only, downloaded by Gradle | EPL-1.0; Public Domain |

QR-код (`qr.py`), розпакування LZO1X і LZHUF, читання DDS та перетворення шрифтів написано в цьому проєкті за відомими форматами, сторонніх бібліотек для них немає.
The QR code (`qr.py`), LZO1X and LZHUF decompression, DDS reading and font conversion are written in this project from known formats, no libraries are used for them.

Матеріалів S.T.A.L.K.E.R. і модів тут немає: програма читає їх з установленої гри.
There are no S.T.A.L.K.E.R. or mod assets here: the program reads them from the installed game.
