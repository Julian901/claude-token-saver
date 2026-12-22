#!/usr/bin/env python3
"""Accuracy of prompt_gate.ask() on hand-labelled (prev, last_asst, new) triples. Does not write the user's gate log."""
import sys, json, collections, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'hooks'))
import prompt_gate as g

F, N, C = 'FOLLOWUP', 'NEW', 'CONTINUE'
D = [
 # (prev user msg, last assistant reply, new msg, gold)
 ("Добавь кнопку логина в header", "Добавил кнопку Login в Header.tsx.", "И ещё сделай её синей", F),
 ("Исправь баг в парсере дат", "Исправил парсинг ISO-дат.", "и вот это тоже поправь: в футере опечатка", F),
 ("Write a function that validates emails", "Done, see validate_email().", "also make it reject disposable domains", F),
 ("Переименуй переменную cnt в counter", "Переименовал в 3 файлах.", "забыл сказать — во всех тестах тоже", F),
 ("Add a loading spinner to the dashboard", "Added <Spinner/> to Dashboard.", "oh and make it respect prefers-reduced-motion", F),
 ("Сделай эндпоинт /users", "Эндпоинт добавлен.", "и ещё пагинацию добавь туда же", F),
 ("Refactor utils.py to use pathlib", "Refactored.", "also add type hints to those functions", F),
 ("Напиши README для проекта", "Готово.", "добавь туда ещё раздел про установку", F),
 ("Fix the flaky login test", "Fixed by adding a wait.", "and while you're at it fix the logout one too", F),
 ("Поменяй цвет фона на тёмный", "Поменял.", "и шрифт сделай побольше", F),
 ("Add dark mode toggle", "Added.", "also persist it in localStorage", F),
 ("Создай таблицу orders", "Создал миграцию.", "и индекс по created_at тоже", F),
 ("Сделай кнопку шире", "Сделал.", "ещё скругли углы", F),
 ("Implement search in the sidebar", "Implemented.", "plus highlight the matched text", F),

 ("Добавь кнопку логина в header", "Добавил кнопку.", "Теперь напиши SQL-миграцию для таблицы заказов", N),
 ("Fix the date parser bug", "Fixed.", "Now help me write a cover letter for a frontend job", N),
 ("Рефакторинг auth модуля", "Готово.", "Как настроить nginx как reverse proxy для Node?", N),
 ("Add pagination to /users", "Done.", "Totally different: set up GitHub Actions CI for the docker build", N),
 ("Исправь опечатку в README", "Исправил.", "Напиши скрипт, который парсит CSV с банковскими выписками", N),
 ("Optimize the SQL query for reports", "Added index.", "Let's design the landing page hero section for a new product", N),
 ("Поправь стили карточки", "Поправил.", "Объясни разницу между TCP и UDP", N),
 ("Write unit tests for the cart", "Written.", "New task: migrate our Postgres 12 DB to 16", N),
 ("Сделай логотип в SVG", "Сделал.", "Теперь займёмся бэкендом: напиши сервис уведомлений на Go", N),
 ("Debug why the build fails on CI", "It was a missing env var.", "Can you review my resume for a PM position?", N),
 ("Добавь экспорт в CSV", "Добавил.", "Составь план тренировок на неделю", N),
 ("Update the Dockerfile base image", "Updated.", "Write a regex that matches Russian phone numbers", N),
 ("Исправь баг с таймзонами", "Исправил.", "а теперь настрой мониторинг в Grafana для сервиса оплат", N),
 ("Add rate limiting middleware", "Added.", "Switching topics: explain how OAuth2 PKCE works", N),

 ("Добавь кнопку логина в header", "Добавил кнопку.", "Почему она не кликается на мобиле?", C),
 ("Fix the parser", "Fixed.", "ok", C),
 ("Сделай рефакторинг", "Предлагаю такой план: 1) ... 2) ... Делать?", "да, делай", C),
 ("Add caching", "Added Redis caching.", "show me the diff", C),
 ("Почини тест", "Починил, но один всё ещё падает.", "вот трейс: AssertionError: 3 != 4 at test_cart.py:41", C),
 ("Implement feature X", "Implemented.", "run the tests", C),
 ("Оптимизируй запрос", "Оптимизировал.", "а что если таблица вырастет до миллиарда строк?", C),
 ("Create the API client", "Created.", "why did you choose axios over fetch?", C),
 ("Добавь логирование", "Добавил.", "нет, так не надо, верни как было", C),
 ("Write the migration", "Written.", "looks good, apply it", C),
 ("Сделай форму регистрации", "Сделал.", "теперь то же самое для формы восстановления пароля", C),
 ("Add input validation", "Added.", "that broke the signup page, here is the error: TypeError undefined is not a function", C),
 ("Объясни, что делает этот код", "Он парсит JSON и ...", "а где тут утечка памяти?", C),
 ("Deploy to staging", "Deployed.", "thanks, now check the logs for errors", C),
]

rows = []
for prev, asst, new, gold in D:
    ctx = f"PREVIOUS user message:\n{prev}\n\nAssistant's last reply (truncated):\n{asst[:400]}\n\nNEW user message:\n{new}"
    t0 = time.time()
    try:
        v = g.ask(ctx)
    except Exception as e:
        v = 'ERR'
    rows.append((gold, v, new, int((time.time() - t0) * 1000)))
conf = collections.Counter((a, b) for a, b, _, _ in rows)
labels = [F, N, C]
print('gold\\pred ' + ' '.join(f'{l:>9}' for l in labels + ['ERR']))
for a in labels:
    print(f'{a:9} ' + ' '.join(f'{conf[(a, b)]:>9}' for b in labels + ['ERR']))
acc = sum(a == b for a, b, _, _ in rows) / len(rows)
flagged = [(a, b) for a, b, _, _ in rows if b in (F, N)]
prec_flag = sum(a == b for a, b in flagged) / max(1, len(flagged))
recall_flag = sum(b == a for a, b, _, _ in rows if a in (F, N)) / sum(a in (F, N) for a, *_ in rows)
fp = sum(1 for a, b, *_ in rows if a == C and b in (F, N))
print(f'accuracy {acc:.2f} | flagged precision {prec_flag:.2f} | recall F/N {recall_flag:.2f} | CONTINUE wrongly flagged {fp}/{sum(a==C for a,*_ in rows)} | median ms {sorted(r[3] for r in rows)[len(rows)//2]}')
for a, b, n, ms in rows:
    if a != b: print(f'  MISS gold={a} pred={b}: {n}')
