# ИИ Кузница — агент по внутренним документам

> **Для хакатона «ИИкузница» · команда bogomol**

ИИ Кузница помогает находить ответы в корпоративных регламентах и объясняет, на каких источниках они основаны. Система учитывает профиль доступа, дату действия редакции, точные реквизиты документов и полноту доказательств. Этот репозиторий содержит хакатонный MVP на синтетическом корпусе; он не подключён к корпоративным источникам Softline и не является production-развёртыванием.

**Текущая разработка:** ветка `develop` · **Срез описания:** 28 ноября 2026 года · **Основной сценарий:** вопрос на русском → поиск по разрешённым источникам → проверяемый ответ с цитатами либо понятное уточнение/сообщение об ограничении.

## Навигация

- [Краткий обзор возможностей](#возможности)
- [Архитектура и диаграммы](#архитектура-и-диаграммы)
- [Как обрабатывается вопрос](#как-обрабатывается-вопрос)
- [Поиск, документы и цитаты](#поиск-документы-и-цитаты)
- [Возможности интерфейса](#возможности-интерфейса)
- [Модули проекта](#модули-проекта)
- [API и MCP](#api-и-mcp)
- [Безопасность и ограничения данных](#безопасность-и-ограничения-данных)
- [Локальный запуск](#локальный-запуск)
- [Проверки и оценка](#проверки-и-оценка)
- [Структура репозитория](#структура-репозитория)
- [Известные ограничения и следующий этап](#известные-ограничения-и-следующий-этап)
- [Документация](#документация)

## Возможности

### Сотрудник

- задаёт вопрос по документам и при необходимости указывает дату, на которую нужен ответ;
- находит точный документ или пункт по реквизитам, а также положения по смыслу и терминам;
- видит ответ вместе с основанием: название документа, редакцию, пункт/страницу, дословную цитату и период действия;
- открывает оригинал документа и сравнивает доступные редакции;
- получает уточняющий вопрос, если решающего условия не хватает;
- получает явный ответ о недостатке данных или конфликте источников вместо выдуманного вывода;
- проходит мастер опубликованного процесса по этапам;
- проверяет договор и видит сопоставленные положения и источники.

### Специалист

Помимо общих возможностей специалисту доступна экспертная зона:

- **Проверка метаданных:** просмотр предложенных полей, решение эксперта и отдельное применение подтверждённых значений;
- **Этапы процессов:** проверка извлечённых фактов и цитат до дальнейшего использования;
- **Источники и совпадения:** анализ совпадающего содержимого с сохранением отдельных документов, владельцев и ACL;
- **Очередь вопросов:** исследование запросов, где доказательств было мало или источники конфликтовали, поиск цитат, подготовка и публикация проверенного ответа;
- **Жизненный цикл экспертных ответов:** редакции, период пересмотра, повторная проверка цитат и доступов, снятие с публикации с причиной;
- **Обратная связь:** журнал оценок и разбор проблемных запусков.

В локальной навигации показываются ссылки на отдельные панели Langfuse, Grafana и Prometheus, если интерфейс открыт на `localhost` или `127.0.0.1` и запущен observability Compose overlay.

### Примеры сценариев корпуса

Демо-корпус намеренно синтетический. Он содержит правила подписания агентского договора ООО «Альфа», несколько редакций Р-12, закрытый для профиля сотрудника приказ П-07, обязанности по этапам процесса и конфликт Р-33. Примеры проверяют не только «нашёл ли агент текст», но и верно ли он применил дату, сумму, исключение и профиль доступа.

| Сценарий | Ожидаемое поведение |
| --- | --- |
| Подписант до порога | Применить базовое правило и процитировать основание. |
| Сумма равна порогу | Проверить включительность порога и применимость исключения на заданную дату. |
| У сотрудника нет доступа к одному основанию | Не раскрывать закрытый документ; вернуть недостаточность доказательств. |
| Запрос на архивную дату | Найти редакцию, действовавшую именно в эту дату. |
| Две редакции противоречат друг другу | Показать конфликт и обе доступные цитаты, не выбирать произвольно. |
| Вопрос по этапу Р-18 | Показать роль/обязанность с цитатой на нумерованный пункт. |

## Архитектура и диаграммы

Приложение построено как **модульный монолит**: один FastAPI backend с модулями по бизнес-возможностям и отдельное SPA на React. PostgreSQL — источник истины для документов, редакций, доступов, сессий и прикладного состояния. Qdrant — поисковый индекс, который можно восстановить из канонических данных. LLM находится за API-границей и вызывается по OpenAI-совместимому Chat Completions API; секрет и модель задаются конфигурацией.

### Компоненты системы

```mermaid
flowchart LR
  Employee[Сотрудник] --> Browser
  Specialist[Специалист] --> Browser
  MCPClient[MCP-клиент] -->|Bearer token / Streamable HTTP| MCP
  Browser[React 19 + TypeScript SPA] -->|HTTPS/HTTP| Web[Nginx web container]
  Web -->|/api и /health proxy| API[FastAPI API]
  MCP --> API
  API --> Routes[API routers и схемы]
  Routes --> Access[Сессии и ACL]
  Routes --> Agent[LangGraph agent]
  Routes --> Reviews[Expert workflows]
  Agent --> Processes[Правила и процессы]
  Agent --> Search[Retrieval service]
  Agent --> LLM[Внешний OpenAI-compatible API]
  Search -->|Разрешённые редакции и цитаты| PG[(PostgreSQL 17)]
  Search -->|Dense + sparse vectors| Qdrant[(Qdrant)]
  Search --> BGE[BGE-M3 CPU encoder]
  Ingestion[Импорт и индексация CLI] --> PG
  Ingestion --> Qdrant
  PG --> Files[Оригиналы в локальном каталоге]
  API -. structured logs / metrics / safe traces .-> Obs[Observability overlay]
  Obs --> Prom[Prometheus]
  Obs --> Grafana[Grafana]
  Obs --> Langfuse[Self-hosted Langfuse]
```

Исходник: [`diagrams/system-architecture.mmd`](diagrams/system-architecture.mmd).

### Последовательность ответа на вопрос

```mermaid
sequenceDiagram
  actor U as Пользователь
  participant UI as React UI
  participant API as FastAPI
  participant G as LangGraph
  participant PG as PostgreSQL
  participant R as Retrieval / Qdrant
  participant L as LLM API (optional)
  U->>UI: Вопрос, профильная сессия, дата
  UI->>API: POST /api/v1/chat/stream (SSE)
  API->>PG: Проверить сессию и principal
  API->>G: Запустить сценарий
  G->>PG: Определить маршрут и разрешённую область
  G->>R: Exact и/или hybrid retrieval
  R->>PG: Ограничить версии ACL и датой
  R->>Qdrant: Dense/sparse поиск по разрешённым version IDs
  Qdrant-->>R: Ранжированные ID фрагментов
  R->>PG: Повторно проверить и получить цитаты
  PG-->>R: Дословные источники и метаданные
  R-->>G: Доказательства
  alt Данных достаточно и нужен связный ответ
    G->>L: Вопрос и только разрешённые выдержки
    L-->>G: Структурированный ответ
    G->>PG: Проверить claim/citation grounding и актуальность
  else Требуется уточнение, конфликт или отказ модели
    G->>G: Сформировать безопасный статус/уточнение/выдержки
  end
  G-->>API: События прогресса и проверенный итог
  API-->>UI: SSE events и citations
  UI-->>U: Ответ, статус и панели источников
```

Исходник: [`diagrams/question-lifecycle.mmd`](diagrams/question-lifecycle.mmd). Точные форматы API и событий см. в [контракте чата](docs/api/chat-v1.md).

### Импорт и публикация документов

```mermaid
flowchart TD
  Manifest[manifest.yaml] --> Validate[Проверка схемы, путей, ID и ACL]
  Source[Markdown / optional DOCX-PDF parser] --> Parse[Извлечение структуры и локаторов]
  Validate --> Parse
  Parse --> Chunk[Нормализация и chunking по пунктам]
  Chunk --> Stable[Стабильные chunk IDs + SHA-256]
  Stable --> PGWrite[Транзакционная публикация реестра, редакций, ACL и правил]
  Stable --> Index{Опция --index}
  Index -->|нет| PGWrite
  Index -->|да| Embed[BGE-M3 dense и sparse embeddings]
  Embed --> QWrite[Запись/обновление Qdrant projection]
  QWrite --> Commit[Завершить публикацию после проверок]
  PGWrite --> Canonical[(PostgreSQL canonical data)]
  Commit --> Canonical
  Canonical --> Query[Поиск всегда повторно валидирует версии и доступ]
```

Исходник: [`diagrams/ingestion-publication.mmd`](diagrams/ingestion-publication.mmd). Параметры manifest и ограничения оригиналов описаны в [README демо-корпуса](fixtures/demo/README.md).

### Модули и зависимости

```mermaid
flowchart TB
  UI[web/src/app + features] --> HTTP[api routers / schemas]
  MCP[MCP tools] --> UseCases[Application use cases]
  HTTP --> UseCases
  UseCases --> Domain[Domain rules and typed contracts]
  UseCases --> Ports[Ports / storage contracts]
  Ports --> PGAdapters[PostgreSQL adapters]
  Ports --> QAdapters[Qdrant and embedding adapters]
  UseCases --> Providers[LLM provider adapter]
  Agent[agent/graph LangGraph] --> UseCases
  Agent --> Domain
```

Исходник: [`diagrams/module-boundaries.mmd`](diagrams/module-boundaries.mmd). Доменная логика не должна зависеть от FastAPI, Qdrant SDK или конкретного LLM SDK. Полная карта и правила изменения модулей — в [module architecture](docs/architecture/module-architecture.md).

### Локальный deployment

```mermaid
flowchart LR
  subgraph Main[Основной docker-compose.yml]
    Web[Nginx + built React SPA]
    API[FastAPI]
    PG[(PostgreSQL volume)]
    Q[(Qdrant volume)]
    Web --> API
    API --> PG
    API --> Q
  end
  subgraph Overlay[Опциональный docker-compose.observability.yml]
    LF[Langfuse web + worker]
    LFDB[(Langfuse PostgreSQL)]
    CH[(ClickHouse)]
    Redis[(Redis)]
    MinIO[(MinIO)]
    Prom[Prometheus]
    Graf[Grafana]
    LF --> LFDB
    LF --> CH
    LF --> Redis
    LF --> MinIO
    Prom --> Graf
  end
  API -. metrics/traces .-> Prom
  API -. optional sanitized tracing .-> LF
```

Исходник: [`diagrams/local-deployment.mmd`](diagrams/local-deployment.mmd). Все локальные порты привязаны к loopback. Observability overlay запускается отдельно и не является обязательной частью обычного `docker compose up`.

## Как обрабатывается вопрос

1. **Сессия и дата.** API проверяет непрозрачную серверную сессию. Запрос получает профиль (`employee` или `specialist`) и дату проверки; если дата не передана, используется `ORGANIZATION_TIMEZONE`.
2. **Выбор сценария.** LangGraph координирует детерминированный маршрут по подписанту, редакции, этапу процесса или общему поиску. Необязательная LLM intent routing может помогать с неоднозначным вопросом; при отключённой настройке, ошибке или низкой уверенности остаётся обычная маршрутизация.
3. **Определение фактов.** Для подписанта извлекаются тип договора, юридическое лицо, сумма и дата. Сумма обрабатывается десятичным типом. При нехватке факта граф запрашивает уточнение.
4. **Фильтрация доступа.** PostgreSQL определяет версии, которые пользователь вправе видеть и которые действуют на выбранную дату. Ограничение включается в exact и векторные ветки; перед использованием каждого результата права и редакция проверяются повторно.
5. **Поиск доказательств.** Точный поиск проверяет номера документов/пунктов. Hybrid RAG объединяет dense и sparse результаты через Reciprocal Rank Fusion (RRF). Идентификаторы фрагментов из Qdrant сами по себе не считаются доказательством; текст цитаты извлекается из PostgreSQL.
6. **Ответ.** При достаточных основаниях LLM API может сформулировать ответ по ограниченному набору источников и вернуть структуру по схеме. Сервер проверяет, что ссылки на цитаты принадлежат найденным доказательствам и остаются актуальными. Бизнес-правила подписания определяются детерминированно, а не делегируются модели.
7. **Безопасный fallback.** При конфликте, недостатке данных, тайм-ауте или некорректном ответе система выдаёт соответствующий статус, а при наличии — только доступные выдержки. Неподтверждённый текст не должен выглядеть как установленный факт.
8. **Поток и восстановление.** Ответ и события прогресса передаются через SSE. Сохранённый run можно восстановить после обрыва соединения; клиент поддерживает идемпотентность и отмену длительного запроса.

## Поиск, документы и цитаты

### Индексация и retrieval

- **Основное хранилище:** PostgreSQL 17 с миграциями Alembic. Здесь хранятся документы, редакции, фрагменты, ACL, правила процесса, сессии, chat runs, экспертные решения и feedback.
- **Векторная проекция:** Qdrant 1.15.5. Индексируются UUID фрагмента и ID версии; исходный текст и ACL остаются в PostgreSQL.
- **Эмбеддинги:** BGE-M3 через FlagEmbedding/Transformers на CPU. Модель вычисляет dense- и sparse-представления. В Docker runtime используется CPU-only PyTorch; сам LLM не скачивается и запускается через API.
- **Слияние:** dense + sparse поиск, точный канал по реквизитам и Reciprocal Rank Fusion. Cross-encoder reranker пока не реализован.
- **Доступ и даты:** фильтр разрешённых редакций строится из PostgreSQL. Редакции имеют полуоткрытый интервал: `effective_from` включительно, `effective_to` исключительно. Фильтрация повторно подтверждается перед выдачей текста.
- **Цитаты:** Markdown даёт нумерованные пункты; DOCX/PDF могут сохранять локаторы пункта/страницы через optional parsing toolchain. Ссылка ведёт к защищённому маршруту оригинала.

PyTorch остаётся зависимостью именно текущей BGE-M3 реализации, а не API LLM. Замена на FastEmbed/ONNX требует отдельной проверки dense+sparse parity, качества поиска, ACL и производительности; это не включено в текущий runtime.

### Импорт

Основной синтетический импорт читает `fixtures/demo/manifest.yaml` и Markdown-файлы. Manifest связывает IDs документа и версии, интервалы, владельцев, источники, ACL, правила процесса и пути originals. Повторный импорт сохраняет стабильные IDs. Изменение текста под уже опубликованным ID версии отклоняется: для обновления нужна новая версия. Опция `--index` создаёт векторную проекцию тем же encoder configuration, что и runtime.

Отдельные workflows добавляют кандидаты метаданных и process stages, но решение эксперта отделено от их применения/публикации. Contract review обрабатывает загруженный документ во временном сценарии и не превращает его автоматически в корпоративный источник.

## Возможности интерфейса

Клиент — feature-first SPA на React 19 и TypeScript. Текущая тема опирается на предоставленный референс сайта Softline: светлая холодная основа, тёмно-синяя типографика, красные акценты, ровная сетка, карточки с тонкими границами. Интерфейс адаптирован для desktop и mobile.

Навигация приложения содержит следующие разделы:

| Вкладка | Профиль | Назначение |
| --- | --- | --- |
| Вопросы по документам | Все | Чат, уточнения, ответы, источники, история редакций и отзывы. |
| Мастер процесса | Все | Пошаговый просмотр опубликованного доступного процесса на выбранную дату. |
| Проверка договора | Все | Анализ временно загруженного договора с evidence report. |
| Проверка метаданных | Специалист | Review кандидатов и явное применение одобренных метаданных. |
| Этапы процессов | Специалист | Проверка извлечённых шагов, фактов и оснований. |
| Источники и совпадения | Специалист | Review совпадений содержимого без объединения ACL и записей. |
| Очередь вопросов | Специалист | Неразрешённые вопросы и lifecycle проверенных ответов. Повторы одинакового вопроса с одинаковой причиной группируются визуально. |

В чате есть панель источника с выдержкой, реквизитами и датами редакции; переход к оригиналу защищён серверной проверкой. На узких экранах сетки складываются, а действия остаются доступны при прокрутке. Ошибки загрузки должны иметь отдельное состояние и кнопку повтора; пустое состояние не подменяет ошибку сервиса.

## Модули проекта

Backend в `src/ai_kuznica/` — модульный монолит с границами по доменам и слоями `domain`, `application`, `ports`, `adapters`, `api` там, где они оправданы. `bootstrap.py` выполняет composition root: собирает конфигурацию, хранилища, граф и маршруты.

| Backend-модуль | Ответственность |
| --- | --- |
| `access/` | Профили, выпуск/проверка/отзыв сессий и principal. |
| `agent/` | LangGraph workflow, state, маршрутизация, генерация, grounding, хранение run и SSE use case. |
| `api/` | FastAPI роутеры, схемы, transport dependencies, ошибки, health и metrics. |
| `documents/` | Реестр, редакции, ACL, chunks, citations, originals, конфликты и дубликаты. |
| `ingestion/` | Manifest validation, парсеры, нормализация, chunking, индексация и CLI. |
| `retrieval/` | Search use case, encoder, Qdrant adapters, fusion и evaluation. |
| `processes/` | Правила подписания, граф процесса, extraction и review кандидатов. |
| `metadata/` | Предложение, review и отдельное применение метаданных. |
| `quality/` | Очередь вопросов, экспертные ответы и lifecycle/review. |
| `feedback/` | Оценка run и журнал обратной связи. |
| `contract_review/` | Временные загруженные файлы, извлечение положений, matching и отчёт. |
| `providers/llm/` | Provider-neutral настройка, HTTP Chat Completions, JSON Schema и failover. |
| `observability/` | Privacy-safe request context, structured logging, metrics и tracing wrappers. |
| `mcp/` | Auth adapter и read-only инструменты для другого MCP клиента. |

Frontend (`web/src/`) разделён на `app/`, `features/`, `entities/` и `shared/`: оболочка не должна забирать на себя бизнес-логику конкретной вкладки. Тесты сгруппированы по типам/модулям: unit, integration, e2e и fixtures; evaluation corpus хранится отдельно в `evals/`.

## API и MCP

API документация FastAPI доступна локально в `/docs`. Основные маршруты:

| Маршрут | Назначение |
| --- | --- |
| `GET /health/live` | Liveness API-процесса. |
| `GET /health/ready` | Готовность PostgreSQL, Qdrant и прогрева encoder при включённом hybrid. |
| `POST /api/v1/demo/session` | Код демо-профиля → HttpOnly cookie session на 8 часов. |
| `POST /api/v1/demo/mcp-session` | Выдача opaque bearer session для MCP-клиента. |
| `POST /api/v1/chat/stream` | Chat turn и результат/прогресс SSE. |
| `GET /api/v1/runs/{run_id}` | Восстановление сохранённого запуска его владельцем. |
| `GET /api/v1/search` | Exact или hybrid поиск с `q`, `as_of`, `limit`. |
| `GET /api/v1/citations/{chunk_id}` | Доступная выдержка и метаданные цитаты. |
| `GET /api/v1/documents/{document_id}/versions` | История редакций и сравнение источников. |
| `/api/v1/metadata-candidates*` | Просмотр/решение/применение кандидатов метаданных. |
| `/api/v1/process-stage-candidates*` | Review черновиков этапов процесса. |
| `/api/v1/quality/*` | Очередь вопросов, поиск evidence, publish/review/retire answers. |
| `/api/v1/contract-review/*` | Временный анализ договора и выдача результата. |
| `GET /metrics` | Prometheus metrics endpoint для внутреннего scrape. |
| `/mcp` | FastMCP stateless HTTP transport в том же FastAPI процессе. |

MCP предоставляет четыре read-only инструмента: `search_documents`, `get_active_edition`, `get_citation`, `find_signatory`. Они вызывают те же application services и правила ACL; прямого SQL или доступа к Qdrant наружу нет. Авторизация использует общий bearer session/token store. Внешний/public endpoint и managed hosting ещё не выбраны.

## Безопасность и ограничения данных

- В репозитории и текущей демонстрации используются только синтетические данные.
- Два демо-кода дают общие профили `employee` и `specialist`; OIDC/SSO, персональные учётные записи и синхронизация групп не входят в MVP.
- Сессия — непрозрачный случайный токен; в PostgreSQL хранится хеш. Cookie HttpOnly имеет срок восемь часов. MCP использует bearer-вариант той же сессии.
- PostgreSQL определяет ACL, Qdrant только возвращает IDs кандидатов. Скрытая цитата и отсутствующая цитата имеют одинаковый `not_found`, чтобы не раскрывать существование закрытых источников.
- LLM получает только разрешённые выдержки, которые нужны текущему вопросу. Никакие LLM ключи не записываются в source или image; `.env` исключён из Git и Docker build context.
- Логи и traces не должны содержать prompts, completions, цитаты, request bodies, authorization headers и query strings. Langfuse tracing отключён по умолчанию и передаёт санитизированные span metadata.
- Внешние материалы из `specs/` и `docs/example/` не считаются разрешёнными для передачи LLM или публикации до подтверждения владельца, версии, ACL и срока действия.
- Локальные сервисные порты привязаны к loopback. Текущую Compose конфигурацию нельзя открывать напрямую в интернет.

Перед публичным показом необходимы отдельные решения по идентификации, rate limiting, TLS/host validation, лимитам расходов LLM, приватному сетевому доступу к БД/Qdrant и размещению оригиналов.

## Локальный запуск

### Требования

- Python 3.12 и [`uv`](https://docs.astral.sh/uv/);
- Node.js 20.19+ или 22.12+, [`pnpm`](https://pnpm.io/);
- Docker Desktop / Docker Engine с Docker Compose v2;
- около 2.3 ГБ свободного места для скачивания фиксированных весов BGE-M3, если используется hybrid retrieval.

### Первый запуск

В PowerShell или терминале из корня репозитория:

```powershell
Copy-Item .env.example .env
# Заполните локальные DEMO_EMPLOYEE_CODE и DEMO_SPECIALIST_CODE.
# Для генерации через внешний API задайте LLM_BASE_URL, LLM_MODEL, LLM_API_KEY.
uv sync --locked
pnpm --dir web install --frozen-lockfile
docker compose up -d --build --wait
docker compose exec -T api alembic upgrade head
docker compose exec -T api python -m ai_kuznica.ingestion /app/fixtures/demo/manifest.yaml
```

Откройте:

- Web UI: `http://localhost:5173`;
- FastAPI docs: `http://127.0.0.1:8000/docs`;
- liveness: `http://127.0.0.1:8000/health/live`;
- readiness: `http://127.0.0.1:8000/health/ready`;
- MCP: `http://127.0.0.1:8000/mcp`.

`docker compose down` останавливает контейнеры, сохраняя именованные volumes. **Не используйте `down -v`, если не собираетесь удалить локальные данные.** Изменение `POSTGRES_PASSWORD` само по себе не меняет пароль роли в уже созданном volume; порядок синхронизации и ротации описан в [secret management](docs/secret-management.md).

### Гибридный поиск и LLM API

Гибридный retrieval использует одинаковую конфигурацию модели для импорта и API. Чтобы включить BGE-M3, задайте `BGE_M3_MODEL=BAAI/bge-m3` или путь к фиксированной локальной модели и переиндексируйте корпус:

```powershell
uv sync --locked --extra retrieval
uv run --locked --extra retrieval python -m ai_kuznica.ingestion fixtures/demo/manifest.yaml --index
```

В Docker API retrieval dependencies включены в image. Первый запуск модели скачивает веса; в readiness отражается прогрев. Без модели сохраняется exact search. Для генерации задайте совместимые `LLM_BASE_URL`, `LLM_MODEL` и `LLM_API_KEY`. Значение `LLM_BASE_URL` задаётся до `/chat/completions`, а ключ хранится только в `.env` или secret manager. При недоступности модели приложение возвращает доступные выдержки/статус, а не маскирует ошибку как уверенный ответ. Поведение failover, timeout и структурированного ответа описано в [LLM provider docs](docs/llm-provider-failover.md).

### Опциональная наблюдаемость

Отдельный стек запускается поверх основного:

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d --build
```

Локальные панели: Langfuse `http://127.0.0.1:3001`, Grafana `http://127.0.0.1:3003`, Prometheus `http://127.0.0.1:9092`. Проверьте [инструкцию локального стека](docs/observability/local-stack.md), включая генерацию локальных секретов и настройку tracing.

## Проверки и оценка

### Автоматические проверки

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
pnpm --dir web build
pnpm --dir web test:e2e
```

Pytest использует маркеры `unit`, `integration`, `e2e`; интеграционные проверки требуют соответствующих сервисов, например отдельной тестовой PostgreSQL. Playwright поднимает тестовый frontend/API согласно `web/playwright.config.*`. Установка browser runtime при первом прогоне:

```powershell
pnpm --dir web exec playwright install chromium
```

Подробные правила деления фикстур, модульных и сквозных сценариев описаны в [testing strategy](docs/architecture/testing-strategy.md). Все research-прогоны, benchmark и отчёты запуска сохраняются в `research/`; corpus для оценки хранится в `evals/`.

### Зафиксированные ориентиры

В текущих отчётах описаны, в частности, 180-case retrieval regression gate, нулевой ACL leak на heldout synthetic set, Recall@5/10 100%, MRR@10 0.9583 и MCP smoke 13/13. Нагрузочные измерения выполнялись на небольшой синтетической базе и CPU машине; они не являются обещанием production throughput. Результаты разных дат и разных конфигураций нельзя складывать в один «единый запуск». Источники — [project status report](reports/project-status-2026-11-28.md) и JSON/Markdown runs в `research/`.

## Структура репозитория

```text
.
├── diagrams/                 # Исходники проектных диаграмм Mermaid
├── docs/                     # Контракты, архитектура, эксплуатация, планы
├── evals/                    # Размеченные синтетические запросы и эталоны
├── fixtures/demo/            # Вымышленные документы и manifest
├── migrations/               # Alembic migrations для PostgreSQL
├── observability/            # Provisioning Prometheus/Grafana и tracing
├── reports/                  # Сводные пользовательские статусы
├── research/                 # Прогоны, benchmark и исследования
├── scripts/                  # CLI, evaluation, backup/recovery утилиты
├── src/ai_kuznica/           # Модульный FastAPI/LangGraph backend
├── tests/                    # Python unit/integration/e2e/fixtures
├── web/                      # React/TypeScript/Vite frontend и Playwright
├── docker-compose.yml        # PostgreSQL, Qdrant, API, Nginx/web
└── docker-compose.observability.yml
```

## Известные ограничения и следующий этап

1. **Публичного deployment пока нет.** Vercel рассматривается как кандидат для Vite SPA; Docker hosting для API, частные PostgreSQL/Qdrant и durable storage требуют сравнительного прогона. Выбор не принят.
2. **MCP локальный.** Внешний HTTPS endpoint и hosted MCP client acceptance впереди; текущие demo bearer tokens не являются корпоративной идентификацией.
3. **Только синтетический корпус.** Перед source-based приёмкой нужно подтвердить owners, source IDs, ACL, редакции и допустимость передачи данных LLM.
4. **BGE-M3 CPU ресурсоёмок.** Нужны замеры холодного старта, RAM/CPU и latency на выбранном хосте. FastEmbed/ONNX не является текущей заменой без parity benchmark.
5. **Отдельный reranker отсутствует.** Добавлять его следует только если eval показывает выигрыш при приемлемом latency.
6. **Нет enterprise SSO и источников-коннекторов.** Это отдельные этапы после синтетического демо и согласования модели доступа.
7. **Backups локальные.** Off-site шифрование, retention, расписание, мониторинг и внешний restore drill ещё не настроены.

Текущий рабочий шаг проекта — 34.4, описание deployment и эксплуатации MCP. После уточнения perimeter данных и владельцев возможен shadow pilot; затем — CI/CD, выбранный hosting и повторяемый deployment/recovery. Детальный порядок шагов находится в [плане реализации](docs/mvp-implementation-plan.md).

## Документация

- [Подробный статус проекта на 28.11.2026](reports/project-status-2026-11-28.md)
- [План разработки и следующие шаги](docs/mvp-implementation-plan.md), [короткий next steps](docs/mvp-next-steps.md)
- [Модульная архитектура](docs/architecture/module-architecture.md), [стратегия тестирования](docs/architecture/testing-strategy.md)
- [Контракт API чата и SSE](docs/api/chat-v1.md)
- [MCP tools](docs/mcp-tools.md), [MCP deployment/operations](docs/mcp-deployment.md)
- [Наблюдаемость](docs/observability/local-stack.md)
- [Секреты](docs/secret-management.md), [резервные копии PostgreSQL](docs/postgres-backups.md), [Qdrant snapshots](docs/qdrant-backups.md), [recovery drill](docs/recovery-drill.md)
- [Исследования и прогоны](research/)

## Вклад в проект

Основная рабочая ветка — `develop`; изменения оформляются небольшими предметными коммитами и публикуются в origin. Для новой функциональности сохраняйте доменные границы и добавляйте проверки соответствующего уровня. Не включайте `.env`, токены, содержимое приватных документов или секреты в коммиты, логи, скриншоты и evaluation artifacts.
