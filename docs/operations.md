# Эксплуатация на Windows x64

Нужны 64-битный Python 3.11+ с pip, Git, системный curl.exe и доступ к GitHub и PyPI. Проверено с Python 3.14. Выполняйте команды в папке репозитория. После слияния PR на новом ПК получите её командой `git clone https://github.com/telldrasilo/PoE-2-MCP.git` и перейдите в `PoE-2-MCP`.

```powershell
python manage.py install
python manage.py start
```

Установка создаёт .venv, builds/inbox и .local. Первая загрузка официального Portable занимает сотни мегабайт. Повторная установка проверяет выбранный PoB без смены версии. Дождитесь сообщения Uvicorn о работе на `http://127.0.0.1:49182`. Адрес MCP — `http://127.0.0.1:49182/mcp` (Streamable HTTP). Оставьте окно открытым. Для локального клиента stdio достаточно запустить `.venv\Scripts\python.exe server.py --stdio` без HTTP.

### Частный плагин

1. В [Platform → Tunnels](https://platform.openai.com/settings/organization/tunnels) создайте туннель для нужного рабочего пространства ChatGPT. Для создания нужны Tunnels Read + Manage. Подготовьте [ограниченный runtime API key](https://platform.openai.com/settings/organization/api-keys) с Tunnels Read + Use. Право Read + Use нужно и создателю плагина.
2. Убедитесь, что запустился именно этот сервер. Во втором PowerShell из той же папки выполните `python manage.py tunnel`. При первом запуске введите ID `tunnel_…`. Ключ вводите только в скрытом локальном запросе. Клиент также понимает переменную CONTROL_PLANE_API_KEY. Скрипт хранит только ID в .local/tunnel-id, запускает официальный doctor и затем run. Для смены ID отредактируйте этот файл. Оставьте оба окна открытыми.
3. В [ChatGPT Plugins](https://chatgpt.com/plugins) выберите **+ → Add custom MCP server → Connection → Tunnel** и тот же туннель. Имя **PoE-2-MCP**, описание «Локальный Path of Building для PoE2», Authentication **No authentication** для локального MCP. Прочитайте предупреждение и выберите **Create as a plugin**. Отдельный архив плагина не нужен. В чате подключите плагин и попросите вызвать `list_builds`, затем найти Spark в `game_data`.

Доступность зависит от рабочего пространства и прав. См. [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels). Не публикуйте этот HTTP-сервер в интернете. Любой клиент с доступом к локальному порту или разрешённому туннелю может читать библиотеку и создавать копии. Данные вызовов и ответы проходят через ChatGPT. Не добавляйте секреты в XML или заметки. Для остановки нажмите Ctrl+C сначала в окне туннеля, затем в окне MCP. При следующем запуске достаточно start и tunnel.

### Обновления

Остановите процессы перед сменой файлов. Копируйте `builds/` для резервного хранения. В `.local/` находятся runtime, указатели версий и параметры туннеля. Они исключены из Git.

| Команда | Действие |
|---|---|
| `python manage.py status` | Активный и предыдущий релизы, последняя версия через GitHub API |
| `python manage.py check` | Создать билд, посчитать, сохранить, закодировать и открыть ещё раз без записи в библиотеку |
| `python manage.py pob` | Скачать последний [официальный Portable](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases) отдельно или проверить уже скачанный. Для конкретного релиза добавьте `--tag vX.Y.Z` |
| `python manage.py rollback` | Проверить предыдущий runtime и поменять местами активный и предыдущий |
| `python manage.py update` | Git pull --ff-only для текущей чистой ветки с origin, зависимости и check. После слияния PR перейдите на основную ветку командами `git switch main`, `git pull --ff-only origin main`, `python manage.py install` |
| `python manage.py client` | Отдельно обновить [tunnel-client](https://github.com/openai/tunnel-client/releases/latest) |

Вернуть код после фактического обновления MCP можно через `git switch --detach (Get-Content .local/previous-mcp)` и `python manage.py install`. Это откат кода с установкой совместимых зависимостей. Для продолжения обновлений вернитесь на ветку через `git switch main`. После смены схем инструментов обновите их в ChatGPT.

При сбое проверки новой версии PoB указатель сохраняется. Не запускайте GUI или его updater внутри .local — для ручной игры откройте XML в отдельной настольной установке. Не удаляйте каталоги активной и предыдущей версий. При отказе GitHub API по лимиту запросов повторите обновление позже. Для работы уже установленного движка сеть не нужна.
