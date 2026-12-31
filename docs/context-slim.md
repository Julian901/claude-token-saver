# Профили контекста: full и slim (замер 2026-12-23)

`ctx slim` или `ctx full` сообщением в чат (токены не тратятся), затем открыть **новый** чат.
`ctx` показывает текущий профиль. Из терминала: `python3 ~/.claude/hooks/ctx_profile.py slim`. Установка: `python3 install.py`.
Профиль общий для всего ПК (`~/.claude/settings.json`), свои правила в файле сохраняются.

## slim отключает

- Инструменты `Artifact`, поиск и предложение плагинов и скиллов (около 2 150 токенов в Desktop).
- MCP-сервер claude-artifacts (около 6 000 токенов в Desktop).
- Описания скиллов (имена остаются): iphone-widget-builder, android-widget-builder, artifact-capabilities,
  claude-approvals, skill-creator, plugin-authoring, eval-builder.

CLI, первый запрос: full 37 193, slim 21 121 (−16 072, −43%). Пункты только для Desktop в этот замер не входят. В замере был отключён и `ScheduleWakeup`; теперь slim его оставляет.

## MCP в Desktop

Схемы взяты из записи Desktop-сессии и подключены в CLI тестовым сервером: это реальные токены API.

| Сервер | Инструментов | Токенов |
|---|---|---|
| Claude_Browser | 20 | 8 972 |
| claude-artifacts | 7 | 6 037 |
| ccd_turn | 1 | 1 101 |
| visualize | 2 | 1 056 |
| ccd_session | 3 | 877 |
| terminal | 1 | 461 |
| Всего | 34 | 18 504 |

В Desktop вместо `Artifact` работает сервер claude-artifacts, slim отключает и его.
Отключение серверов и правил в самом Desktop не проверено.
