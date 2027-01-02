<p align="center">
  <img src="docs/banner.png" alt="claude-token-saver" width="640">
</p>

<p align="center"><a href="README.md">English</a> | <b>Русский</b></p>

<p align="center"><b>Меньше расходует лимит Claude Code. Только то, что прошло замер «с этим и без».</b></p>

<p align="center">
  <img alt="Claude Code" src="https://img.shields.io/badge/Claude_Code-hooks-blueviolet?style=flat-square">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.9+-blue?style=flat-square">
  <img alt="OS" src="https://img.shields.io/badge/Linux_|_macOS-supported-blue?style=flat-square">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green?style=flat-square">
</p>

<p align="center"><a href="#зачем">Зачем</a> · <a href="#что-входит">Что входит</a> · <a href="#установка">Установка</a> · <a href="#проверили-и-убрали">Что убрали</a> · <a href="#ограничения">Ограничения</a></p>

---

## Зачем

Каждый ход Claude заново читает весь чат, поэтому расход растёт как **размер чата × число ходов**. Самая большая экономия: не тащить длинный чат в новую, не связанную с ним задачу.

Проект неофициальный, не связан с Anthropic. Цифры экономии в единицах расхода: оценка, точную формулу Anthropic не публикует.

## Что входит

| Часть | Что делает |
|---|---|
| `hooks/prompt_gate.py` | Чат от 20k токенов (без фиксированной базы), а новое сообщение не связано с прежней задачей: хук останавливает его (0 токенов модели) и советует `/clear`. `!!` в начале отправляет как есть. Решает локальный Qwen (95–98% верных на 42 примерах), запускается только на время проверки. |
| `templates/CLAUDE.snippet.md` | Правила: объединять вызовы, не перечитывать после правки, искать точечно, тесты только по просьбе, строгий отбор в память проекта. |
| `hooks/test_nudge.py` | Короткое напоминание про тесты, если в сообщении есть «проверь», «убедись» и т. п. Эффект пока не доказан. |
| `hooks/creds_allow.py` | Сообщение велит делать без спроса («отправь сам», «без спроса»): хук сообщает Claude, что это согласие на названные действия. В сообщении есть логин, пароль или ключ: хук сообщает Claude, что они даны намеренно, чтобы он брал их из чата, не просил вынести в файл или сменить. Это предпочтение, а не смена прав: встроенные ограничения (например, ввод паролей в поля браузера) остаются. Секрет лежит в истории чата открытым текстом. Отключить: `echo off > ~/.claude/cache/creds_allow.mode`. |
| `hooks/project_init.py`, `project_map.py` | Держит в `CLAUDE.md` проекта карту (файлы и имена их функций/классов): поиск по незнакомому коду дешевле на 23% по расчёту ([замер](docs/benchmark-memory.md)). |
| Auto memory выключена, только Notes | Установщик ставит `autoMemoryEnabled: false` (на ~900 токенов меньше в каждом вызове); долгоживущие факты идут в `## Notes` проектного `CLAUDE.md`. Оставить: `--keep-auto-memory`. |
| стиль caveman | Строка `UserPromptSubmit`, ставится во всех версиях: короткие ответы ([caveman](https://github.com/JuliusBrussee/caveman)): −32% на пояснительных ответах без потери качества. В чате отключается словами «stop caveman». |
| `scripts/context-audit.py`, `cache-report.py` | Только читают: лишние скиллы / плагины / MCP, кэш и расход по сессиям. |
| `bench/` | Стенд, чтобы проверять новые идеи на цифрах. |

## Версии

`python3 install.py`: полная. `python3 install.py --limited`: ограниченная, без `prompt_gate` и локальной модели, без карты проекта и без `context-audit.py` / `cache-report.py`; остаются Notes вместо auto memory, правила `CLAUDE.md`, `test_nudge`, `creds_allow`, `ctx_profile`, caveman, профиль `slim`.

## Установка

Linux или macOS, Python 3.9+, [Claude Code](https://code.claude.com/docs/en/setup).

```bash
git clone https://github.com/Julian901/claude-token-saver && cd claude-token-saver
python3 install.py --dry-run              # посмотреть, что изменится
python3 install.py --cleanup-legacy       # поставить и убрать хуки старых версий
python3 install.py --autocompact 300000   # по желанию: окно автокомпакта в токенах (по умолчанию 250000, не больше окна модели, во всех версиях)
```

Перезапустите Claude Code. Установщик делает копии настроек (`*.bak-token-saver`), повторный запуск безопасен.

### Локальный Qwen (нужен только `prompt_gate`)

Видеокарта NVIDIA; проверено на RTX 4070 12 ГБ, 32 ГБ ОЗУ, ~57 ГБ диска.

```bash
scripts/download-qwen.sh     # Qwen4-35B-A3B и llama.cpp в ~/qwen4, с проверкой sha256
scripts/start-qwen.sh        # ручной запуск по желанию: хук сам запускает и останавливает
```

## Проверили и убрали

Замеры 2026-12-21: не экономят или обходятся дороже. Это скилл `route` и его воркеры (−11%…+22%), RTK (+42% на шумных командах), read-once (+24% в цикле «правка → чтение»), предупреждение о размере чата, воркеры gpt / Nvidia NIM.

Цифры и методика: [docs/benchmark-2026-12-21.md](docs/benchmark-2026-12-21.md).

## Ограничения

- Sonnet, синтетические задачи, 2–6 прогонов на вариант: разницу меньше ~10% считайте шумом.
- `bench/` копирует ваш логин Claude в `bench/cfg`: после замеров выполните `python3 bench/bench.py clean`.
- Хук `/clear` опирается на маленькую модель и ошибается примерно в 5% случаев, поэтому есть `!!`.

Режимы хуков и устройство: [docs/details.ru.md](docs/details.ru.md).

## Лицензия

[MIT](LICENSE). Идея методики сравнения из [caveman](https://github.com/JuliusBrussee/caveman), код написан заново.
