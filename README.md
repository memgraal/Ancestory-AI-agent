# Ancestory AI Agent

Python-проект для поиска архивных записей и проверки родственных связей. Требования лежат в `docs/`.

## Локальная настройка

Из корня проекта выполните команды с Python 3.10 или новее.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
cp -n .env.example .env
```

`pip install -e .` устанавливает проект и зависимости из `requirements.txt`. Чтобы установить только зависимости, выполните `python -m pip install -r requirements.txt`.

В `.env` задайте `YANDEX_API_KEY` и `YANDEX_FOLDER_ID`. Pydantic Settings загружает их с приоритетом переменных окружения. Приложение собирает URI модели `gpt://<идентификатор_каталога>/yandexgpt/latest` и использует Chat Completions API Yandex AI Studio через OpenAI Agents SDK. [Документация Yandex Cloud](https://yandex.cloud/ru/docs/tutorials/serverless/create-ai-agent-function)

```sh
python -m ancestory
```

Команда загружает настройки и создаёт клиент SDK локально. На этом этапе проверка обходится без API-запросов.

## Веб-поиск

Поисковик подключает локальный [artfix/web-search-mcp](https://github.com/artfix/web-search-mcp) через stdio. Сервер устанавливается вместе с проектом по закреплённой ревизии Git и ищет через Google, Bing и DuckDuckGo без ключа поискового API. Вызовы модели при запуске `--research` идут в Yandex AI Studio отдельно.

```sh
python -m ancestory --check-web-search
python -m ancestory --research "Найди на сайте Росархива информацию об обращениях граждан"
```

Для страниц, которым требуется браузерный рендеринг, установите Chromium в текущее окружение.

```sh
PLAYWRIGHT_BROWSERS_PATH=0 python -m playwright install chromium
```

## Экспорт GEDCOM

Поисковик использует [стартовые ресурсы ex-ussr-kinship-research](https://github.com/DenisSergeevitch/ex-ussr-kinship-research/blob/main/references/seed-sources.md). При запуске с `--gedcom-dir` результат поиска проходит проверку, после которой для каждой документированной связи создаётся отдельный файл GEDCOM 5.5.1 в UTF-8. В файл входят оба человека, их связь, ссылки и архивные локаторы, если они есть в источниках. Поддерживаются связь с отцом или матерью, супружество и связь между братьями или сёстрами.

```sh
python -m ancestory --research "Найди запись о рождении Анны Петровой, около 1900 года, Тульская губерния" --gedcom-dir exports
```

Экспорт использует [python-gedcom](https://pypi.org/project/python-gedcom/). Папка `exports/` в корне проекта исключена из Git.

## Сканы и фотографии

Для изображений используется Qwen 3.6 в Yandex AI Studio. Путь модели можно задать в `YANDEX_VISION_MODEL_PATH`. Сканы JPG, PNG и WebP или выбранные страницы PDF отправляются в API как изображения. Каждый вызов чтения скана обрабатывает до шести страниц, по одному запросу на страницу. У PDF с большим числом страниц выберите нужные через `--page`.

```sh
python -m ancestory --read-scan scan.pdf --page 2 --page 4
python -m ancestory --research "Кто указан как отец в записи?" --scan scan.jpg
python -m ancestory --compare-photos photo1.jpg photo2.png
```

Расшифровка отмечает сомнительные места. Сравнение фотографий помогает сопоставить детали снимков, например форму, подписи и штампы ателье. Для поиска и проверки родства приложение продолжает использовать текстовую модель. [Документация Yandex AI Studio](https://aistudio.yandex.ru/ru/docs/ai-studio/operations/generation/multimodels-request)

## Структура кода

- `src/ancestory/config.py` загружает и проверяет настройки через Pydantic Settings.
- `src/ancestory/constants.py` хранит таймауты, лимиты и значения интеграций по умолчанию.
- `src/ancestory/yandex.py` собирает клиент Yandex AI Studio и проверяет инициализацию модели.
- `src/ancestory/__main__.py` запускает локальные проверки и агента поиска из командной строки.
- `src/ancestory/agents/` содержит заготовки агентов для подготовки запроса, поиска и проверки родства.
- `src/ancestory/agents/rules/` хранит инструкции агентов и шаблон письма в Markdown. Изменения инструкций применяются при следующем создании агента, а изменения шаблона — при следующем составлении письма.
- `src/ancestory/utils.py` содержит загрузку Markdown и проверку HTTP-ссылок.
- `src/ancestory/tools/archive_request.py` принимает заполненный черновик по форме с сайта архива. Если поисковик не смог получить подходящую форму, инструмент готовит письмо по локальному `archive_request.md`.
- `src/ancestory/mcp/web_search.py` запускает локальный MCP и открывает поисковику инструменты поиска и чтения страниц и документов.
- `src/ancestory/models.py` описывает людей, источники и родственные связи.
- `src/ancestory/gedcom/` собирает и проверяет GEDCOM-документы.
- `src/ancestory/services/gedcom_export.py` отбирает документированные связи и сохраняет файлы.
