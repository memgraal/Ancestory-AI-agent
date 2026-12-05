# Ancestory AI Agent

Python-проект для поиска архивных записей и проверки родственных связей. Требования лежат в `docs/`.

## Веб-интерфейс

Для учебного режима ключи API не нужны. В первом терминале, из корня проекта с активным виртуальным окружением:

```sh
python -m ancestory.web
```

Во втором терминале (Node.js 22+):

```sh
cd web
npm ci
npm run dev
```

Откройте `http://localhost:5173`. В учебном режиме есть два вымышленных случая: Анна Петрова с расхождениями в записях и два Ивана Соколова с разными родителями. Второй пример можно выбрать в новом диалоге. Учебный режим отвечает без вызова модели.

Для **архивного режима** настройте `.env`, выполните `python scripts/build_amherst_corpus.py` и запустите API с `python -m ancestory.web --archive archive-data/amherst.jsonl`. Подборка Амхерста содержит 10 отчётов и 51 страницу; [здесь контрольный вопрос и ссылка на проверенную запись](docs/archive-corpus.md). Поисковик вызывает локальный MCP `search_archive`, проверяющий сопоставляет найденные страницы, а ссылки берутся из индекса. Вопрос и выбранные архивные фрагменты обрабатываются Yandex AI Studio; заметки остаются в браузере и не отправляются. Режимы не смешивают историю и заметки.

Для **онлайн-поиска без локального импорта** запустите `python -m ancestory.web --internet-archive`. Чтобы искать одновременно в локальном корпусе и онлайн, укажите оба флага: `python -m ancestory.web --archive archive-data/amherst.jsonl --internet-archive`. OCR открытого новгородского издания кэшируется в памяти на 5 минут и не записывается на диск. Проверка источника без модели и другие кандидаты — в [каталоге источников](docs/archive-sources.md).

Для **личной сверки карточек ОБД «Мемориал»** укажите ID до восьми открытых карточек: `python -m ancestory.web --memorial-record ID1 --memorial-record ID2`. Чат читает выбранные карточки и показывает возможные семейные связи отдельно от подтверждённых; у каждой версии есть источники и способ проверки. Это не поиск по всему сайту и не чтение оригинальных сканов. Нужна настройка Yandex AI Studio.

Проверки: `python -m unittest discover -s tests` из корня, `npm run build` из `web/`.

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
