# claude-token-saver

Набор, который снижает расход лимита подписки Claude Code: тяжёлое чтение и поиск уходят бесплатным моделям, а мусорный вывод и повторные чтения режутся хуками. Основной логикой и дизайном по-прежнему занимается Claude.

> Неофициальный проект, не связан с Anthropic, Nvidia и авторами упомянутых инструментов. Цифры экономии ниже и в `route.py stats` - оценки, точных правил подсчёта лимита Anthropic не публикует.

## Что входит

| Часть | Что делает | Чьё |
|---|---|---|
| `skills/route` - **route** | Скилл + `route.py`: отдаёт чтение, поиск, разбор логов и текст со скриншотов воркерам (локальный Qwen4, Nvidia NIM через Free Claude Code). Сам переключается между ними при ошибке, таймауте, 429 и лимитах. Считает сэкономленные токены. Основную логику и дизайн воркерам не отдаёт. | этот репозиторий |
| `hooks/route_guard.py` - **route_guard** | Хук: блокирует широкие `grep -r`/серии чтений и подсказывает использовать `route`, потому что скилл сам срабатывает лишь примерно в половине случаев. | этот репозиторий |
| `mcp/route_mcp.py` - **route MCP** | Тот же `route` как нативный инструмент `route_delegate`: Claude видит его в списке инструментов и вызывает одним вызовом. Идея из `agents/delegate` в [caveman](https://github.com/JuliusBrussee/caveman) (Apache-2.0), код написан заново. | этот репозиторий |
| `scripts/claude-trim.sh` - **trim-2** (по желанию) | Запуск `claude` через локальный прокси [Caveman](https://github.com/JuliusBrussee/caveman): модель trim-2 оставляет в результатах инструментов только строки, нужные текущему запросу. Не меняет конфиг Claude. | сторонний (Apache-2.0), обёртка наша |
| [RTK](https://github.com/rtk-ai/rtk) | Хук: сжимает вывод команд, тестов и сборок (по заявлению автора, 60-90%). | сторонний |
| [read-once](https://github.com/Bande-a-Bonnot/Boucle-framework/tree/main/tools/read-once) | Хук: блокирует повторное чтение неизменённых файлов. | сторонний |
| Автокомпакт | Встроенная функция Claude Code, порог ставит `install.py` (70%). | Anthropic |
| [Free Claude Code](https://github.com/Alishahryar1/free-claude-code) | Прокси: даёт воркеру `nim` модели Nvidia бесплатно, а также позволяет запускать Claude Code на них. | сторонний |
| [pi](https://pi.dev) | Агент-«руки» воркеров (чтение файлов, картинки). | сторонний |
| [caveman](https://github.com/JuliusBrussee/caveman) (по желанию) | Плагин коротких ответов - меньше выходных токенов. | сторонний |

Правила в `CLAUDE.md` (параллельные вызовы, меньше ходов, запрет делегировать логику и дизайн) ставит `install.py`.

## Установка

Нужны: Linux/macOS, Python 3.9+, Node (для pi).

### 1. Claude Code и pi
- Claude Code: <https://code.claude.com/docs/en/setup>
- pi: `curl -fsSL https://pi.dev/install.sh | sh` (убедись, что команда `pi` доступна в `PATH`)

### 2. Free Claude Code + ключ Nvidia (бесплатные модели)
1. Создай ключ на <https://build.nvidia.com/settings/api-keys> (нужен аккаунт Nvidia, вход может потребовать подтверждение телефона; доступность зависит от региона).
2. Поставь Free Claude Code (читай скрипт перед запуском): <https://github.com/Alishahryar1/free-claude-code#quick-start>
   Установщик ставит сразу много агентов; можно только сам прокси: `uv tool install --python 3.14.10 free-claude-code`.
3. Запусти `fcc-server` - откроется панель Admin. Providers -> NVIDIA NIM -> Add key -> вставь ключ -> Save.
4. Model Config -> **Default Model** выбери из выпадающего списка, например `nvidia_nim/minimaxai/minimax-m3.1-flash`; в **Fallback Models** добавь по очереди `nvidia_nim/z-ai/glm-5.3-flash`, `nvidia_nim/stepfun-ai/step-5-preview`, `nvidia_nim/qwen/qwen4-35b-a3b`; Inherit не трогай; Apply.
   Список бесплатных моделей Nvidia часто меняется: если строки нет, нажми Refresh models и возьми похожую. Загрузка бесплатного тарифа тоже скачет: в день проверки `qwen/qwen4-35b-a3b` отвечал за секунду, а часть других моделей по минуте.
5. Проверка: `curl -s localhost:8082/health` -> `{"status":"healthy"}`.

### 3. Этот репозиторий
```bash
git clone https://github.com/Julian901/claude-token-saver && cd claude-token-saver
python3 install.py --dry-run   # посмотреть, что изменится
python3 install.py             # бэкапы: *.bak-token-saver
```
Меняет `~/.claude/settings.json` (хуки, `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=70`), `~/.claude/CLAUDE.md` (блок между маркерами), копирует скилл и хук, создаёт `~/.config/route/`. Перезапусти Claude Code. Проверка: `python3 ~/.claude/skills/route/route.py status`.

### 4. Сторонние хуки (ссылки, ставятся их родными установщиками)
- **RTK**: `curl -fsSL https://raw.githubusercontent.com/rtk-ai/rtk/refs/heads/master/install.sh | sh`, затем `rtk init -g --agent claude`. Сэкономлено: `rtk gain`. Сырой вывод: `rtk bypass КОМАНДА`.
- **read-once**: клон <https://github.com/Bande-a-Bonnot/Boucle-framework>, затем `cd tools/read-once && ./read-once install`. Режим жёсткой блокировки: в `~/.claude/settings.json` -> `"env": {"READ_ONCE_MODE": "deny"}`. Если установщик не добавил хук `PostCompact`, добавь его на `~/.claude/read-once/compact.sh` (см. README read-once).
- **caveman** (по желанию): <https://github.com/JuliusBrussee/caveman>.

### 5. trim-2 из Caveman (по желанию, только терминал)
```bash
scripts/claude-trim.sh            # вместо `claude`; нужен Node >= 22.13
scripts/claude-trim.sh --off      # только счётчик, ничего не переписывается (для сравнения A/B)
```
Что известно: автор заявляет на 32 задачах (Sonnet 5.5) удешевление сессий на 42,9% при 32/32 выполненных; офлайн-прогон `go run ./benchmarks/trim2-bench --mode offline` мы воспроизвели: 307 140 -> 43 972 токенов на проводе (-85,7%). Живой замер стоимости (42,9%) мы не проверяли. Работает и с API-ключом, и с подпиской Pro/Max (авторизация проходит насквозь). Десктопное приложение так обернуть нельзя. Это сторонний прокси между Claude Code и API: читай [docs](https://github.com/JuliusBrussee/caveman/blob/main/docs/technical/agent-wrapping.md), прежде чем включать. Не проверено нами сквозным запуском `claude`.

### 6. Локальный Qwen4 (по желанию, нужна NVIDIA GPU)
Проверено на RTX 4070 (12 ГБ видеопамяти), 32 ГБ ОЗУ, ~57 ГБ диска.
- Модель: [ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF), ревизия `5ad37d0645bfce69cab202c1077fad1243e25bed`, файл `IQ3_XXS` (3-бит квантизация Qwen4-35B-A3B, MoE; это не дистиллят) + таблица n-gram + `mmproj` для картинок. Контрольные суммы проверяются.
- Рантайм: llama.cpp **b13146**, сборка CUDA 12.8 для Linux x64.
```bash
scripts/download-qwen.sh        # качает всё в ~/qwen4 (докачка и sha256 включены)
scripts/start-qwen.sh           # ручной запуск llama-server на :18742
```
Чтобы `route` сам запускал и гасил модель (через 10 минут простоя), впиши в `~/.config/route/config.json`:
`"qwen_start_cmd": "/полный/путь/к/scripts/start-qwen.sh"`.
Без локальной модели `route` работает только через `nim`.

## MCP-версия route
`install.py` копирует `mcp/route_mcp.py` в `~/.claude/mcp/` и регистрирует её командой `claude mcp add -s user route -- python3 ~/.claude/mcp/route_mcp.py` (пропустить: `--no-mcp`). Один инструмент `route_delegate(prompt, cwd, worker, files, images, private)`. Переключение, лимиты и счётчик те же, что у `route.py`.

## Использование
```bash
python3 ~/.claude/skills/route/route.py qwen "Найди все места, где подключаются шрифты, дай path:line" --cwd ./проект
python3 ~/.claude/skills/route/route.py qwen "Что написано на скриншоте?" --image shot.png
python3 ~/.claude/skills/route/route.py nim  "Суммируй этот лог" --files app.log --private   # --private = только локально
python3 ~/.claude/skills/route/route.py stats       # вызовы, сэкономленные токены
python3 ~/.claude/skills/route/route.py calibrate 40  # % недельного лимита из приложения -> оценка в % лимита
```
Обычно вручную вызывать не нужно: хуки напоминают Claude про `route`, и он вызывает его сам. Если мелкий поиск нужен без делегирования, добавь к Bash-команде `# noroute`.

## Как это считает экономию
Токены, которые Claude прочитал бы сам, минус бриф и ответ воркера, умноженные на вес: вход 1, запись кэша 1,25, чтение кэша 0,1, выход 5 (оценка сообщества). `calibrate` подбирает размер недельного лимита по вашей реальной статистике. На практике роутер экономит единицы процентов расхода; основной выигрыш дают RTK, read-once и привычка делать `/clear` между задачами.

## Ограничения
- Скилл срабатывает по решению модели, поэтому поставлены хуки; блокировка PreToolUse в пользовательском `settings.json` у части пользователей, по их сообщениям, срабатывает нестабильно.
- Воркеры читают файлы, но не имеют shell. Облачный воркер видит содержимое файлов: секреты ему не отдавайте (`--private`).
- Бесплатные тарифы и список моделей Nvidia могут меняться без предупреждения.

Лицензия: MIT (см. `LICENSE`). Сторонние проекты имеют собственные лицензии. Идеи MCP-делегирования и методики сравнения взяты из [caveman](https://github.com/JuliusBrussee/caveman) (Apache-2.0), их код сюда не копировался.
