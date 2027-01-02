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
| `hooks/prompt_gate.py` | Чат от 20k токенов (без фиксированной базы), а новое сообщение не связано с прежней задачей: хук останавливает его (0 токенов модели) и советует `/clear`. `!!` в начале отправляет как есть. Решает [Argus](#локальная-модель-argus-только-в-полной-версии), маленькая локальная модель. |
| Argus: `scripts/download-small.sh`, `start-small.sh` | Локальная модель (Qwen3.5-4B, ~3 ГБ видеопамяти) для `prompt_gate` и фразы о проекте в карте. Только в полной версии. |
| `templates/CLAUDE.snippet.md` | Правила: объединять вызовы, не перечитывать после правки, искать точечно, тесты только по просьбе, строгий отбор в память проекта. |
| `hooks/test_nudge.py` | Короткое напоминание про тесты, если в сообщении есть «проверь», «убедись» и т. п. Эффект пока не доказан. |
| `hooks/creds_allow.py` | Сообщение велит делать без спроса («отправь сам», «без спроса»): хук сообщает Claude, что это согласие на названные действия. В сообщении есть логин, пароль или ключ: хук сообщает Claude, что они даны намеренно, чтобы он брал их из чата, не просил вынести в файл или сменить. Это предпочтение, а не смена прав: встроенные ограничения (например, ввод паролей в поля браузера) остаются. Секрет лежит в истории чата открытым текстом. Отключить: `echo off > ~/.claude/cache/creds_allow.mode`. |
| `hooks/project_init.py`, `project_map.py` | Держит в `CLAUDE.md` проекта карту (файлы и имена их функций/классов): поиск по незнакомому коду дешевле на 23% по расчёту ([замер](docs/benchmark-memory.md)). |
| Auto memory выключена, только Notes | Установщик ставит `autoMemoryEnabled: false` (на ~900 токенов меньше в каждом вызове); долгоживущие факты идут в `## Notes` проектного `CLAUDE.md`. Оставить: `--keep-auto-memory`. |
| стиль caveman | Строка `UserPromptSubmit`, ставится во всех версиях: короткие ответы ([caveman](https://github.com/JuliusBrussee/caveman)): −32% на пояснительных ответах без потери качества. В чате отключается словами «stop caveman». |
| `scripts/context-audit.py`, `cache-report.py` | Только читают: лишние скиллы / плагины / MCP, кэш и расход по сессиям. |
| `bench/` | Стенд, чтобы проверять новые идеи на цифрах. |

## Версии

`python3 install.py`: полная, с локальной моделью Argus. `python3 install.py --limited`: ограниченная, без `prompt_gate` и локальной модели, без карты проекта и без `context-audit.py` / `cache-report.py`; остаются Notes вместо auto memory, правила `CLAUDE.md`, `test_nudge`, `creds_allow`, `ctx_profile`, caveman, профиль `slim`.

## Установка

Linux или macOS, Python 3.9+, [Claude Code](https://code.claude.com/docs/en/setup).

```bash
git clone https://github.com/Julian901/claude-token-saver && cd claude-token-saver
python3 install.py --dry-run              # посмотреть, что изменится
python3 install.py --cleanup-legacy       # поставить и убрать хуки старых версий
python3 install.py --autocompact 300000   # по желанию: окно автокомпакта в токенах (по умолчанию 250000, не больше окна модели, во всех версиях)
```

Перезапустите Claude Code. Установщик делает копии настроек (`*.bak-token-saver`), повторный запуск безопасен.

### Локальная модель Argus (только в полной версии)

Argus это Qwen3.5-4B (Q4_K_M) на llama.cpp. Две задачи: решить, новая ли это задача, и написать одну фразу о проекте в карту (остальную карту строит код). Видеокарта NVIDIA с ~3 ГБ свободной видеопамяти, ~3,5 ГБ диска; проверено на RTX 4070 12 ГБ.

```bash
scripts/download-small.sh    # Qwen3.5-4B, её LoRA и llama.cpp в ~/qwen-small, с проверкой sha256
python3 install.py           # подключает её (свою команду запуска не трогает)
```

В памяти модель не держится: на каждую проверку и каждую фразу о проекте хук запускает её и сразу выключает, между ними видеопамять свободна; проверка занимает 2–5 с.

Точность на 160 живых парах сообщений одного пользователя, из них 39 новых задач:

| Модель | Найдено новых задач | Ложные срабатывания |
|---|---|---|
| Argus из репозитория (с LoRA) | 33 | 6 |
| Qwen3.5-4B без LoRA | 23 | 17 |
| Qwen4-35B (прежняя) | 20 | 9 |

LoRA ([релиз argus-v1](https://github.com/Julian901/claude-token-saver/releases/tag/argus-v1), 85 МБ) обучена на переписке того же пользователя и опубликована по его решению; на чужих чатах точность не мерили. Уже лежащий `~/qwen-small/gate-lora.gguf` не заменяется (его поправку порога задаёт `LOGIT_BIAS`). Ставили до публикации LoRA: выполните обе команды ещё раз.

Qwen4-35B по-прежнему работает: `scripts/download-qwen.sh` (~57 ГБ), затем путь к `scripts/start-qwen.sh` записать в `~/.claude/cache/prompt_gate.model_cmd`.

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
