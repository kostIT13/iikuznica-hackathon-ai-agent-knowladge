# Целевая модульная архитектура

Документ фиксирует целевую структуру ИИ Кузницы и порядок постепенного перехода к ней. Проект остаётся **модульным монолитом**: один backend deployable, одна транзакционная PostgreSQL, Qdrant как отдельный поисковый индекс, но домены и направления изменений разделены пакетами и внутренними подмодулями.

## Зачем делить модули на подмодули

Каталог верхнего уровня обозначает бизнес-домен или техническую границу. Подмодули внутри него разделяют ответственность: API/контракт, применение сценария, чистые правила предметной области, доступ к данным и внешние интеграции. Это позволяет менять поиск, граф агента, импорт и UI независимо, не превращая каждый домен в набор несвязанных файлов.

Декомпозиция не должна создавать пакет на каждый класс или функцию. Подмодуль вводится, когда у ответственности есть самостоятельный контракт, отдельные причины меняться или собственные тесты. Простые функции остаются рядом с тем сценарием, которому принадлежат.

## Архитектурные правила

1. **Границы — по бизнес-доменам.** Backend-домены: `access`, `documents`, `ingestion`, `retrieval`, `processes`, `agent`, `feedback`, `quality`. `api` — входной транспорт, `providers` и `infrastructure` — адаптеры внешнего мира.
2. **Зависимости направлены внутрь.** HTTP-роутер вызывает application/use-case слой. Сценарий использует доменные правила и порты. Адаптеры PostgreSQL, Qdrant и LLM реализуют порты. Домен не импортирует FastAPI, SQLAlchemy, Qdrant или SDK провайдера.
3. **`bootstrap.py` — composition root.** Здесь создаются настройки, подключения, репозитории, клиенты, граф и приложение; домены не создают глобальные подключения сами.
4. **LangGraph координирует шаги, но не владеет правилами.** Состояние и узлы графа живут в `agent`; выбор подписанта, применимость редакции, проверка цитаты и политика доступа остаются тестируемыми функциями/сервисами соответствующего домена.
5. **PostgreSQL — источник истины.** Qdrant — пересоздаваемая проекция для retrieval. Индексация и публикация версий управляются ingestion/documents-сценариями и не позволяют частично опубликованным данным попасть в поиск.
6. **API-контракты не совпадают с ORM.** Входные и выходные схемы находятся у транспортного/API слоя; сущности домена и таблицы хранения не отдаются напрямую.
7. **Нет циклических и приватных междоменных импортов.** Другой домен использует публичный application contract, порт или типы общего контракта, но не импортирует `internal`, `repository` или ORM-модели соседа.
8. **Общие модули остаются небольшими.** `shared`/`common` допускает только действительно общие примитивы (идентификаторы, часы, ошибки, наблюдаемость), а не бизнес-логику «на всякий случай».
9. **Миграция по одному срезу.** При переносе сначала фиксируем текущий контракт тестом, перемещаем один связный сценарий и импорты атомарно, затем запускаем затронутые и полные проверки. Не переименовываем всю систему за один коммит.

## Backend: целевая структура

```text
src/ai_kuznica/
  bootstrap.py                 # composition root: app, зависимости и lifecycle
  config.py                    # конфигурация процесса
  api/                         # HTTP/SSE transport; без бизнес-правил
    routers/                   # chat, search, documents, feedback, health, demo
    schemas/                   # request/response модели API
    dependencies.py            # сборка request-scoped зависимостей
    errors.py                  # отображение прикладных ошибок в HTTP
  access/
    domain/                    # identity, role, access decision/policy
    application/               # login/session и проверка разрешения
    ports/                     # session/access storage contracts
    adapters/                  # cookie/session persistence
  documents/
    domain/                    # document, edition, chunk, citation, lifecycle
    application/               # register, publish, resolve edition, read citation
    ports/                     # registry, source-file и index contracts
    adapters/postgres/         # SQLAlchemy repository и mapping
  ingestion/
    application/               # import package, retry, orchestration
    manifest/                  # manifest parsing and validation
    parsers/                   # Markdown, DOCX, PDF; OCR как отдельный adapter
    normalization/             # структура, таблицы, metadata normalization
    chunking/                  # section parsing, parent-child chunks
    indexing/                  # запись embeddings и upsert в retrieval index
  retrieval/
    application/               # search use case и policy/filter composition
    domain/                    # query, candidate, ranking result, search mode
    ports/                     # dense/sparse encoder, lexical/vector index, reranker
    fusion/                     # RRF и другие оцениваемые стратегии
    adapters/qdrant/            # Qdrant client, schema и фильтры индекса
    adapters/embeddings/        # BGE-M3 adapter и warmup
    adapters/reranking/         # reranker adapter; подключать после benchmark
  processes/
    domain/                    # signatory/ownership rules, validity, conflicts
    application/               # resolve signatory, edition, process owner
    ports/                      # rules repository
    adapters/postgres/         # persistence and query mapping
    extraction/
      domain/                  # row provenance and unapproved rule/process drafts
      application/             # source-bound extraction and proposal use cases
      ports/                   # candidate-store contract
      adapters/markdown/       # numbered paragraphs and table parsing
      adapters/postgres/       # candidate storage separate from active rules
    application/review_stages.py # specialist decision, source quote verification and audit
    review/                     # shared reviewer UI/workflows and controlled publication
  agent/
    application/               # chat use case и orchestration facade
    graph/                      # StateGraph, state, nodes, edges
    routing/                    # deterministic routing и opt-in LLM router
    prompts/                    # версионируемые инструкции и templates
    grounding/                  # quote checks, claim review, injection guards
    contracts/                  # внутренний типизированный результат агента
  feedback/
    domain/                    # rating and run feedback
    application/               # submit rating, list journal
    ports/                      # feedback persistence contract
    adapters/postgres/
  quality/
    domain/                    # escalated issue and verified answer lifecycle
    application/               # capture unanswered questions, specialist review
    ports/                     # issue/answer store contracts
    adapters/postgres/         # queue, audit, curated knowledge persistence
  providers/
    llm/                        # provider-neutral protocol + Chat Completions adapter
  infrastructure/
    postgres/                   # engine, session factory, shared transaction support
    observability/              # logging, metrics, trace correlation
```

Структура показывает **целевое направление**, а не требование немедленно создать все пустые каталоги. Подпакеты появляются вместе с переносом реальной ответственности. Сейчас `api`, `agent`, `documents`, `ingestion`, `processes`, `providers` и `retrieval` разделены на подмодули по реальным границам. PostgreSQL adapters остаются внутри своих доменов; общий инфраструктурный слой появится только при выделении самостоятельной ответственности.

### Карта текущих файлов и желаемого назначения

| Текущий код | Целевой подмодуль | Граница ответственности |
| --- | --- | --- |
| `api/routers/chat.py`, `search.py`, `documents.py`, `feedback.py`, `health.py`, `demo.py` | `api/routers/` | HTTP/SSE валидация и вызов application contracts; общий principal dependency находится в `api/dependencies.py` |
| `api/schemas/citations.py`, `api/errors.py` | `api/schemas/`, `api/` | Схема и рендер цитаты не зависят от роутера документов; общий HTTP error mapping |
| `agent/graph/workflow.py`, `graph/state.py` (перенесены из `workflow.py`) | `agent/graph/` | Состояние, узлы, переходы и сборка графа |
| `agent/routing/intent.py`, `deterministic.py`, `signatory_input.py` | `agent/routing/` | LLM/deterministic классификация и извлечение параметров вопроса |
| `agent/generation/answer.py`, `grounding.py` (перенесены из `generation.py`) | `agent/generation/` | Вызов модели отделён от локальной проверки цитат, чисел и injection-команд |
| `agent/application/chat.py` (перенесён из `chat.py`) | `agent/application/` | Координация одного chat turn, idempotency и resume |
| `agent/persistence/schema.py` (перенесён из `schema.py`) | `agent/persistence/` | Таблицы прогонов и технических ошибок |
| `feedback/application/journal.py`, `feedback/contracts.py` (перенесены из `agent/feedback.py`) | `feedback/application/`, `feedback/` | Отдельный feature для оценок и журнала обратной связи |
| `access/domain/models.py`, `ports/sessions.py`, `application/sessions.py` | `access/domain/`, `ports/`, `application/` | Principal содержит профиль и session ID; порт resolver позволяет API не зависеть от реализации демо-сессии |
| `access/adapters/postgres/schema.py`, `sessions.py` | `access/adapters/postgres/` | Таблица сессий и SQL-хранилище |
| `retrieval/application/search.py` (перенесён из `service.py`) | `retrieval/application/` | Поисковый use case, ограничения и композиция кандидатов |
| `retrieval/domain/models.py`, `application/results.py`, `ports/encoder.py` | `retrieval/domain/`, `retrieval/application/`, `retrieval/ports/` | Независимые типы embedding, результат use case и encoder contract |
| `retrieval/adapters/embeddings/bge_m3.py`, `warmup.py` | `retrieval/adapters/embeddings/` | BGE-M3 и lifecycle модели |
| `retrieval/adapters/qdrant/index.py` (перенесён из `qdrant.py`) | `retrieval/adapters/qdrant/` | Qdrant-specific schema/query implementation |
| `retrieval/evaluation/regression.py` (перенесён из `regression.py`) | `retrieval/evaluation/` | Оценка качества отделена от runtime retrieval use case |
| `ingestion/indexing/publication.py` (выделен из `retrieval/service.py`) | `ingestion/indexing/` | Подготовка embedding и запись векторной проекции публикации |
| `documents/domain/chunks.py`, `domain/models.py` | `documents/domain/` | Чистые типы редакций, фрагментов, цитат и конфликтов |
| `documents/application/catalog.py` | `documents/application/` | Авторизованные сценарии карточек документов, истории, конфликтов и выдачи файла |
| `documents/adapters/postgres/schema.py`, `registry.py`, `publication.py` | `documents/adapters/postgres/` | SQLAlchemy таблицы, чтение разрешённых данных и атомарная публикация |
| `documents/adapters/postgres/duplicates.py`, `api/routers/document_duplicates.py`, `features/documents/` | `documents` provenance/review | Стабильный source identity и владелец хранятся отдельно от редакций; exact-hash пары становятся кандидатами с аудируемым решением без слияния документов/ACL |
| `documents/adapters/filesystem/sources.py` | `documents/adapters/filesystem/` | Проверенное чтение локального Markdown и fingerprint источника |
| `ingestion/manifest/models.py`, `manifest/prepare.py` | `ingestion/manifest/` | Схема/валидация YAML отделена от подготовки пакета документов и правил |
| `ingestion/chunking/markdown.py`, `indexing/publication.py` | `ingestion/chunking/`, `ingestion/indexing/` | Отдельные стадии разбиения контента и публикации поисковой проекции |
| `ingestion/cli/main.py`, `ingestion/__main__.py` | `ingestion/cli/` | CLI — composition layer; `python -m ai_kuznica.ingestion` сохранён |
| `processes/domain/signatory.py` | `processes/domain/` | Чистые правила выбора подписанта, result types и подготовленные правила |
| `processes/application/signatory.py`, `ports/signatory.py` | `processes/application/`, `ports/` | Use case решения и контракт загрузки применимых правил |
| `processes/adapters/postgres/schema.py`, `publication.py`, `signatory.py` | `processes/adapters/postgres/` | Таблицы, публикация правил и SQL-загрузка для signatory use case |
| `processes/extraction/domain/`, `application/`, `ports/`, `adapters/` | `processes/extraction/` | Source-bound предложения для signing matrices и numbered process stages. `signatory_matrix_candidates` и `process_stage_candidates` остаются отдельно от активных правил до expert-review/publish use case; source quotes валидируются до записи |
| `processes/domain/stages.py`, `application/stages.py`, `ports/stages.py`, `adapters/postgres/stage_graph*.py` | `processes/` process graph | Отдельный опубликованный graph хранится по редакции/fingerprint; PostgreSQL adapter обеспечивает публикацию после экспертного approval, ACL/date-filtered чтение и точные ссылки на исходные чанки. Application use case разрешает этап детерминированно и возвращает уточнение при неоднозначности; LangGraph передаёт остальные случаи в grounded retrieval |
| `providers/llm/settings.py`, `contracts.py`, `client.py` | `providers/llm/` | Настройки подключения, типизированные результаты/ошибки и OpenAI-compatible structured completion adapter; `open_llm_client` управляет общим HTTP client lifecycle |
| `ingestion/parsers/docling.py` | `ingestion/parsers/` | Optional DOCX/PDF adapter с OCR, table extraction, лимитами, page locators и fail-closed поведением при частичной конвертации |

Файл можно оставить на текущем месте, если переезд создаст только косметический churn. Карта служит целевым назначением для изменений и последующих небольших рефакторингов.

## Frontend: feature-first, но с внутренними слоями

```text
web/src/
  app/                         # bootstrap UI, router, providers, global styles
    api/                       # readiness endpoint client owned by app shell
  pages/                       # композиция экранов по маршрутам
  features/
    chat/
      api/                      # chat/SSE requests owned by feature
      model/                    # hooks, state, types, formatting/use cases
      ui/                       # ChatWorkspace, SignatoryTrace, RunRating...
    sources/
      api/
      model/
      ui/                       # panel, edition history/timeline/conflicts
    session/
      api/
      model/
      ui/
    feedback/
      api/
      ui/
  entities/                    # общие модели Document, Edition, Citation, Run
  shared/
    api/                        # HTTP/SSE transport and base error handling
    ui/                         # повторно используемые primitives
    lib/                        # date, formatting, runtime helpers
    config/                     # client configuration
```

Не переносить компонент ради формальной симметрии. Существующие `features/chat`, `features/sources`, `features/session` уже дают правильную feature-first основу. Первым шагом разделить файлы только при реальном росте: API/модель/представление живут рядом внутри feature; `shared/api` содержит низкоуровневый transport, а функции конкретного endpoint принадлежат feature.

Выполненный web-срез следует этому правилу: endpoint-функции находятся в `chat/api`, `sources/api`, `session/api`, `feedback/api`; UI крупных фич разнесён по `ui/`, локальное форматирование — по `model/`. Общие `Citation`, `Result`, `Profile` и feedback contracts вынесены в `entities/`. `shared/api` оставлен для HTTP error handling и SSE parser, а health endpoint client принадлежит `app/api`.

## Интеграции, база и MCP

- SQLAlchemy модели и миграции не импортируются из другого домена как публичный контракт. Application порт скрывает таблицы за репозиторием, когда текущие прямые зависимости затрудняют тестирование или создают связность.
- Qdrant и embedding модель скрыты за retrieval ports. Доменный `Candidate` содержит стабильный chunk ID и ranking metadata; текст и доступ подтверждаются через canonical store до ответа пользователю.
- LLM API вызывается через provider adapter. Ключи и URL не попадают в доменные объекты, журналы и trace attributes.
- MCP добавлять как отдельный transport adapter поверх стабильных application use cases. MCP tool не вызывает graph internals, SQL или Qdrant напрямую; пользовательская identity и ACL применяются теми же сервисами, что и HTTP.
- Bearer и cookie — два transport способа передать один непрозрачный server-side demo session token.
- LangGraph, FastAPI и MCP остаются заменяемыми адаптерами вокруг прикладных сценариев, а не центром всей бизнес-логики.

## Тестирование и критерии завершения подмодуля

- Целевой порядок каталогов: сначала уровень (`unit`, `integration`, `e2e`), затем домен/модуль; reusable fixtures отделены от корпусов приложения. Правила классификации, markers и постепенный перенос существующих файлов описаны в [стратегии тестирования](testing-strategy.md).
- `web/tests/e2e/` содержит browser journeys; unit/component тесты размещаются в `web/tests/unit/<feature>/`.
- Существующий набор остаётся на исторических путях до переноса по одному срезу вместе с работающей CI-конфигурацией. Смешанный по уровню файл сначала разделяется.
- Импорт новых внутренних модулей должен идти через явный public contract домена. Не добавлять широкие `__init__.py` re-export chains.
- Для каждого среза: затронутые тесты, статические проверки, импорт приложения, сценарий отказа, если меняется интеграция. Полный набор запускается на логической вехе, а не для механического переименования каждого файла.
- Рефакторинг не меняет API, SSE события, поведение прав, цитат, fallback и миграций без отдельной продуктовой причины.

## Порядок перехода

1. **Зафиксировать границы и карту файлов** — этот документ; текущие сценарии и публичные контракты остаются неизменными.
2. **Retrieval — первый структурный срез выполнен.** Вынесены domain types и ports, search use case, Qdrant/BGE-M3 adapters и regression evaluation; подготовка и запись векторов публикации принадлежат `ingestion`. Следующие изменения retrieval должны сохранять эти границы. Реализацию reranker не включать, пока benchmark из шага 14 плана не сможет подтвердить качество и задержку.
3. **Agent — первый структурный срез выполнен.** Разнесены chat application, LangGraph workflow/state, intent и deterministic routing, генерация и grounding, persistence schema; feedback journal выделен в собственный feature. Поведение и transport contracts сохранены. Следующая внутренняя декомпозиция chat persistence/contracts делается только при выделении отдельного use case или адаптера.
4. **Documents и ingestion — первый структурный срез выполнен.** Отделены domain models от PostgreSQL/filesystem adapters; добавлен `DocumentCatalog` application use case для авторизованных чтений; manifest models отделены от подготовки; chunking, vector indexing и CLI разложены по подмодулям. Сохранены прежний запуск `python -m ai_kuznica.ingestion` и атомарная последовательность PostgreSQL/Qdrant. Следующие изменения не должны вводить cross-domain импорты ORM-моделей; прикладные use cases выделяются по мере появления самостоятельного сценария.
5. **Processes и access — первый структурный срез выполнен.** Профили и session policy отделены от Postgres store; выбор подписанта вынесен в domain, rule store — в port/adapter, приложение связывает правила с разрешёнными цитатами. API сессий и поведения доступа не менялись.
6. **API — первый структурный срез выполнен.** Роутеры сгруппированы в `api/routers/`; зависимость principal вынесена в `api/dependencies.py`; схема и рендер цитат живут в `api/schemas/citations.py`, чтобы chat/search не импортировали роутер документов. Ошибки HTTP остаются централизованными в `api/errors.py`, маршруты подключаются в composition root.
7. **Providers — первый структурный срез выполнен.** Настройки, ошибки/результаты и Chat Completions adapter разделены на `providers/llm/settings.py`, `contracts.py`, `client.py`. Генерация и intent routing используют общий `open_llm_client` для lifecycle HTTP connection pool; schema validation, payload, timeout и fallback остаются прежними. SDK и provider-specific ветвления не добавлялись.
8. **Web features — первый структурный срез выполнен.** Endpoint-клиенты перенесены к своим feature owners, shared API оставлен transport-only; общие типы вынесены в `entities/`; chat/sources/session UI и model code разделены по подпакетам; feedback выделен из chat. Проверка TypeScript проходит, URL и поведение запросов сохранены.
9. **Тестовые границы и документация — первый структурный срез выполнен; структура по типу принята как целевая.** Существующие backend tests сгруппированы по доменам, browser acceptance — в `web/tests/`; переезд в `unit/`, `integration/`, `e2e/` выполняется постепенно при изменении соответствующего модуля. Классификация и правила fixtures/evals записаны в [testing strategy](testing-strategy.md).

Структурный переход завершён в пределах существующих модулей. Следующие подпакеты и переносы создаются вместе с новыми use cases или отдельными ответственностями, а не заранее ради пустого целевого дерева.

Каждый этап выполняется отдельным небольшим изменением в текущей рабочей ветке `develop`, фиксируется отдельным смысловым коммитом и не требует изменения пользовательского API.
