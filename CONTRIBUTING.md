# Як узяти участь

*English summary below.*

**Помилка.** Опиши її в [Issues](https://github.com/VictorMolokanov/STALKER-PDA-CONNECT/issues): гра та її версія, система, що робив і що сталося. Для мода додай текст із кнопки «Копіювати звіт» у вікні «Що знайдено», шляхів твого комп'ютера в ньому немає.

**Мод.** Спробуй «Додати мод» у лаунчері. Якщо чогось бракує, доповни профіль за README і запропонуй його в `profiles/`. Профіль це лише дані.

**Мова.** Скопіюй `lang/en.json`, переклади значення, перевір командою `python3 -m unittest tests.test_languages`.

**Код.**

- Клієнт обходиться стандартною бібліотекою Python, PySide6 потрібен лише лаунчеру. Апка для Android теж без залежностей.
- Сторінка `phone/` має працювати на Android 8: ES5, без `gap` у flex, `inset` та `aspect-ratio`.
- Підписи лежать у `lang/`, у коді їх немає. Пояснення в коді українською.
- Перед запитом на злиття: `python3 -m unittest`.

**Чого не приймаємо.**

- Файлів гри чи модів: текстур, карт, шрифтів, звуків, текстів, збережень. Знімки екрана гри теж не клади в репозиторій.
- Чужого коду, ліцензія якого не поєднується з AGPL-3.0.
- Запису в пам'ять гри, крім наявного вибору активного завдання, і будь-чого для мережевої гри.
- Ключів, паролів і домашніх шляхів.

Надсилаючи код, ти погоджуєшся поширювати його за AGPL-3.0.

## In English

Report bugs in [Issues](https://github.com/VictorMolokanov/STALKER-PDA-CONNECT/issues) with the game version, your system and, for mods, the text from "Copy the report". New languages go to `lang/`, mod profiles to `profiles/`. The client uses only the Python standard library, the page must stay ES5 for Android 8. Run `python3 -m unittest` before a pull request. Do not send game or mod assets, code incompatible with AGPL-3.0, memory writes beyond the existing task switch, anything for multiplayer, or keys and personal paths. Contributions are licensed under AGPL-3.0.
