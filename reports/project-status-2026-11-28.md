# ИИ Кузница — подробный статус проекта

**Дата среза:** 28 ноября 2026 года  
**Ветка разработки:** `develop`  
**Назначение:** хакатонный MVP корпоративного агента по внутренним документам  
**Данные:** только синтетический демо-корпус; подключение источников компании Softline и внешняя LLM-обработка реальных документов не разрешены этим срезом.

Этот файл сводит в одно место текущее назначение, архитектуру, реализованные возможности, результаты проверок, ограничения и дальнейшие шаги. Он актуальнее исторического [среза MVP от 24 ноября](../docs/mvp-status.md) и дополняет [пошаговый план](../docs/mvp-implementation-plan.md). Значения секретов, коды входа и содержимое `.env` в отчёт не включены.

## 1. Кратко о проекте

ИИ Кузница помогает сотрудникам находить ответы в корпоративных регламентах, получать ссылки на дословные выдержки, учитывать дату действия редакции и применять опубликованные правила процесса. Ответы строятся с проверяемой опорой на документы и ограничиваются правами профиля.

Текущая реализация — модульный монолит: React/TypeScript клиент и FastAPI API; LangGraph управляет сценарием вопроса; PostgreSQL является источником истины для документов, версий, ACL и состояния приложения; Qdrant хранит поисковые векторы; BGE‑M3 формирует плотные и разреженные представления локально на CPU. Генерация текста выполняется через внешний OpenAI-совместимый Chat Completions API, если он настроен.

Проект готов к локальной демонстрации на синтетических данных. Размещение в интернете, source-based приёмка переданных корпоративных материалов и production credentials не настроены.

## 2. Что умеет пользователь

- Войти как `employee` или `specialist` по отдельному коду демо-профиля. Сессия хранится на сервере в виде хеша случайного токена и истекает через восемь часов.
- Задать вопрос на русском языке и, при необходимости, выбрать дату, на которую нужно оценить редакцию.
- Искать по номеру документа/пункта и по смыслу. Точный канал доступен без модели эмбеддингов; гибридный использует dense, sparse и RRF.
- Получить ответ, статус недостатка оснований, уточняющий вопрос или конфликт источников. Доступность документа и цитаты повторно проверяется по профилю и дате.
- Открыть выдержку, пункт или страницу, период действия редакции и доступный оригинал. История помогает сопоставить выдержки разных редакций.
- Запросить детерминированный ответ о подписанте агентского договора. Сервис учитывает юрлицо, дату, сумму, пороговые правила и исключения; при недостающем условии задаёт уточнение.
- Использовать specialist workspace для проверки метаданных, правил процесса, вопросов без ответа и экспертных ответов.
- Проверить документы через contract review workflow: временно извлечь структуру из DOCX/PDF, сопоставить положения с правилами и показать отчёт с цитированными источниками.
- Подключить второй MCP-клиент к тем же поиску, цитатам и правилам через FastMCP.

В комплекте есть синтетические граничные сценарии: закрытый приказ П‑07, несколько редакций Р‑12 и конфликт редакций Р‑33.

## 3. Архитектура и стек

| Слой | Текущая реализация |
| --- | --- |
| Web UI | React 19, TypeScript, Vite, pnpm; feature-first структура и тема по направлению сайта Softline. |
| API | Python 3.12, FastAPI, Uvicorn, Pydantic, HTTPX. |
| Agent workflow | LangGraph StateGraph; детерминированные маршруты, уточнения, генерация и проверка результата. |
| LLM | Настраиваемый внешний OpenAI-совместимый API, строгий JSON Schema, опциональный резервный endpoint. |
| Документы и бизнес-данные | PostgreSQL 17, SQLAlchemy Core, psycopg, Alembic. PostgreSQL определяет доступность документов и цитат. |
| Поиск | BGE‑M3 через FlagEmbedding/Transformers на CPU; Qdrant 1.15.5; exact, dense, sparse, RRF. |
| MCP | FastMCP 4 stateless HTTP transport, смонтирован в FastAPI по `/mcp`. |
| Наблюдаемость | Санитизированные JSON HTTP события, Prometheus metrics, безопасные spans через self-hosted Langfuse; локальный Grafana/Prometheus/Langfuse Compose stack. |
| Локальная инфраструктура | Docker Compose: PostgreSQL, Qdrant, FastAPI и Nginx/web. Отдельный Compose для observability. |
| Проверки | pytest/pytest markers, Ruff, TypeScript, Playwright/E2E, retrieval/eval сценарии и отдельные research-прогоны. |

PyTorch сейчас нужен установленному runtime BGE‑M3 через FlagEmbedding/Transformers. Исследование совместимости FastEmbed/ONNX показало, что это не drop-in замена для используемого dense+sparse поиска; смена требует отдельного benchmark и регрессионного gate. Отдельный cross-encoder reranker не внедрён.

### Модульные границы backend

| Модуль | Ответственность |
| --- | --- |
| `access/` | Профили и server-side сессии, общий для cookie и Bearer transport principal. |
| `agent/` | Chat use case, LangGraph workflow/state, маршрутизация, grounding, generation, run lifecycle и streaming. |
| `api/` | HTTP роутеры, схемы, ошибки и transport dependencies. |
| `documents/` | Доменные модели, PostgreSQL registry, версии, ACL, citations, оригиналы и каталог. |
| `ingestion/` | YAML manifest, Markdown parsing, chunking, indexing и CLI публикации. |
| `retrieval/` | Search use case, BGE‑M3 encoder, Qdrant adapters, ranking/evaluation. |
| `processes/` | Детерминированные правила подписания и граф этапов процесса. |
| `metadata/` | Извлечение, review и применение метаданных как черновиков. |
| `quality/`, `feedback/` | Очередь вопросов без ответа, проверенные ответы, lifecycle и feedback journal. |
| `contract_review/` | Источники временных файлов, Docling adapter, matching и findings. |
| `observability/` | Request context, sanitization, HTTP metrics и trace wrappers. |
| `providers/llm/` | Настройки API провайдера, typed errors, структурированный HTTP клиент и failover. |
| `mcp/` | FastMCP auth adapter, composition services и инструменты по business capability. |

Веб-клиент разделён по `features/` (chat, sources, session, feedback), общие типы принадлежат `entities/`, транспортный слой — `shared/`. Подробные правила и карта файлов: [module architecture](../docs/architecture/module-architecture.md).

## 4. Данные, импорт и versioning

- Синтетический корпус описан в `fixtures/demo/manifest.yaml` и Markdown-файлах. Исторический статус указывает 15 документов, 18 редакций и 18 фрагментов; перед каждой демонстрацией фактический состав нужно сверить с выводом import CLI и активными volumes.
- Manifest задаёт document/version IDs, интервалы действия, разрешённые профили, связи замещения и process rules. Интервалы полуоткрытые: `effective_from` включительно, `effective_to` исключительно.
- Markdown импортируется штатным CLI без Docling. Optional document-parsing adapter обрабатывает DOCX/PDF, таблицы, страницы и OCR для сканированных PDF; source-review flows остаются отдельными от публикации.
- Повторный импорт сохраняет стабильные chunk IDs. Изменение текста под опубликованным `version_id` отклоняется; для новой редакции нужен новый version ID.
- Публикация документов, ACL и правил использует транзакционную логику PostgreSQL. Векторная публикация подготавливается до финального изменения; результат Qdrant затем сверяется с canonical PostgreSQL records.
- Оригиналы сейчас находятся в каталоге приложения/fixtures. Для внешней площадки нужна согласованная модель durable/object storage и URL выдачи.

## 5. Чат, поиск и безопасная генерация

1. FastAPI определяет principal, принимает вопрос и дату.
2. LangGraph выбирает детерминированный сценарий: подписант, версия, этап или общий поиск. Необязательная LLM intent routing может уточнить маршрут, но при недоступности/низкой уверенности остаётся deterministic path.
3. PostgreSQL строит профиль- и date-scoped разрешённую область поиска.
4. Exact поиск использует номер документа и пункта. Гибридный режим объединяет BGE‑M3 dense/sparse результаты через RRF и повторно получает citation/evidence из PostgreSQL.
5. LLM получает только ограниченный набор доступных выдержек. Структурированный ответ валидируется по схеме; ссылки должны относиться к переданным sources; текст проверяется grounding, цитатами и при включённой настройке semantic review.
6. При отказе модели, невалидной структуре или недостаточной поддержке граф показывает доступные выдержки либо сообщает, что доказательств недостаточно.

Имеются HTTP/SSE этапы, durable run state, idempotency и cooperative cancellation. Клиент умеет восстановить run после разрыва, а проверенные answer claims выдаются только после проверок и повторной проверки доступа к цитатам.

## 6. MCP для второго клиента: актуальный статус

Шаг 34 разделён на четыре подшага.

### 34.1–34.2 — runtime/auth и инструменты

- FastMCP stateless HTTP app работает в том же API процессе по `/mcp`; отдельный контейнер не нужен.
- `POST /api/v1/demo/mcp-session` выдаёт восьмичасовой Bearer token; это opaque demo session, совместимая с общим session store и logout/revocation.
- TokenVerifier проверяет сессию; каждый инструмент повторно разрешает principal перед доступом к сервису.
- Доступны read-only `search_documents`, `get_active_edition`, `get_citation`, `find_signatory`. Они делегируют существующим application services, а не обращаются к raw SQL/Qdrant напрямую.
- Скрытая и отсутствующая цитата имеют одинаковый ответ `not_found`.

### 34.3 — локальная проверка

Локальный FastMCP Client обнаружил все четыре инструмента; проверены search, edition/citation lookup, signatory tool, employee/specialist ACL, missing/invalid/expired/revoked token. **13 из 13 checks прошли** на синтетическом Compose стенде. Полный web UI и внешний hosted client не проверялись. Отчёт и повторяемый сценарий: [run JSON](../research/mcp/runs/mcp-smoke-20261128.json), [script](../research/mcp/evaluate_mcp_smoke.py).

### 34.4 — deployment/operations, в работе

Публичный HTTPS endpoint ещё не существует. В текущем подшаге документируются deployment варианты, secret handling, private networking, TLS, rate limiting и эксплуатационные smoke. Хостинг пока не выбран; переносить MCP endpoint в публичную сеть до решения по abuse protection и внешним секретам нельзя.

Подробное описание инструментов: [MCP tools](../docs/mcp-tools.md).

## 7. Безопасность, приватность, доступ

- В разработке и исследованиях используются synthetic fixtures. Приёмка переданных DOCX/спецификаций как принадлежащих заказчику источников заблокирована до подтверждения owner, version ID, ACL и сроков действия. Fixtures могут ограничивать LLM calls; соблюдайте этот флаг.
- OIDC/SSO отложен: сейчас общие демо-коды и два профиля, это не enterprise identity и не модель production авторизации.
- Демо-коды/LLM credentials хранятся только локально в `.env` либо будут храниться в secret manager выбранного хостинга. `.env`, backup folders и ключи исключены из Git/build context.
- HTTP логи избегают query strings, body, headers с авторизацией и содержимого документов. Traces не содержат prompt/response/evidence text; внешний tracing не включён автоматически.
- PostgreSQL/Qdrant опубликованы только на loopback в локальном Compose. Локальный stack не следует напрямую открывать в интернет.
- MCP Bearer token — долгоживущая (8 часов) demo-сессия; выдаётся через общий код доступа. Перед публичным запуском требуются лимиты на token issuance и MCP calls либо закрытый доступ по allowlist/edge policy.

## 8. Наблюдаемость, backups и recovery

- Наблюдаемость: request/trace correlation, санитизированные structured logs, low-cardinality Prometheus counters/histograms, self-hosted Langfuse traces; Compose-конфигурация Grafana/Prometheus/Langfuse отдельная.
- PostgreSQL backup: custom logical `pg_dump`, manifest/checksums, проверка архива, атомарная публикация и согласованный Alembic revision.
- Qdrant backup: collection snapshots, локальные архивы с checksums/manifest.
- Recovery rehearsal: `scripts/recovery/restore_demo.py` запускает изолированный Compose project с отдельными томами и портами; восстанавливает PostgreSQL/Qdrant, применяет миграции и сопоставляет chunk/version IDs.
- Успешный изолированный drill прошёл на synthetic baseline: 18 DB chunks сопоставились с Qdrant; 576 дополнительных точек были вне version scope restored DB; exact citation/ACL API smoke прошёл. Отчёт: [restore run](../research/recovery/runs/restore-drill-ai-kuznica-restore-20261128d.json).
- Восстановленные default и baseline volumes ранее содержали разошедшиеся PostgreSQL/Qdrant пары; одна пара была отклонена. Поэтому перед production recovery важна согласованная остановка writers, хранение пары backup artifacts и отдельное тестовое восстановление.
- Backups сейчас локальные, не зашифрованы, без remote retention/cleanup; это не production backup service.

## 9. Подтверждённые исследования и проверки

Даты/результаты ниже относятся к сохранённым запускам, а не к единому свежему прогону всей системы:

| Область | Подтверждённый результат | Ограничение/отчёт |
| --- | --- | --- |
| Retrieval tuning, chunking v3 | 180-case regression gate прошёл; heldout ACL leak rate — 0; production inference batch 8 выбран после неудачи batch 4 на отдельном MRR gate. | [embedding research](../research/retrieval/embedding-performance.md), [baseline rebase](../research/retrieval/runs/baseline-rebase-20261127.json). |
| API performance | Warm profile: 0% errors, около 1.22–1.27 req/s при concurrency 2–8; p95 до 6.64 s. | Малый корпус, CPU, прогретый процесс; не production capacity. |
| Synthetic browser acceptance | В плане записан E2E 26/26 на desktop/mobile и quality lifecycle 6/6 на unit/integration. | [acceptance run](../research/acceptance/runs/synthetic-demo-e2e-20261126.json). |
| LLM failover | Offline `httpx.MockTransport` проверил 8 случаев: primary success, fallback по timeout/network/429/503, no fallback по 400/schema error, оба providers failed. Все случаи прошли; реальных внешних запросов не было. | [run](../research/recovery/runs/llm-failover-simulation-20261128.json). |
| Recovery | Изолированное восстановление и exact API ACL/citation smoke прошли для baseline volume pair. | [run](../research/recovery/runs/restore-drill-ai-kuznica-restore-20261128d.json). |
| MCP | Local client discovery/tools/auth/ACL — 13/13 checks. | [run](../research/mcp/runs/mcp-smoke-20261128.json); внешний hosted endpoint не проверялся. |

Последняя полная автоматическая CI матрица по всему проекту этим отчётом не запускалась. Проверки локального MCP подшага выполнялись отдельным smoke script; `.env` и токены не попадали в отчёты.

## 10. Известные ограничения и открытые риски

1. **Публичный deployment отсутствует.** Нет выбранного provider/region/domain, production secrets, TLS edge, public MCP client check или production managed data stores.
2. **MCP demo auth не является production identity.** Общий код доступа, 8h Bearer sessions и отсутствие application-level rate limiting допустимы только в ограниченном синтетическом демо-контуре.
3. **External LLM quality.** Failover policy проверена локальной симуляцией, но live primary/fallback credentials не проверены. Acceptance по source-based предоставленным материалам ограничена; не отправлять эти документы LLM без explicit approval.
4. **Гибридный поиск имеет ресурсоёмкий CPU runtime.** Нужны capacity/cold-start, memory и query latency измерения на выбранном хосте. FastEmbed/ONNX и batch alternatives не заменены без parity gate.
5. **Хранилище originals.** Сейчас это локальный каталог; внешнему deployment нужен защищённый object storage/volume, а источники должны оставаться ACL/date-scoped.
6. **Backups не являются off-site service.** Требуются шифрование, удалённое хранение, retention, owner, alerting и реальная периодичность после выбора платформы.
7. **Acceptance corpus/owners.** Переданные материалы требуют подтверждения метаданных, ACL и версияции; существующие синтетические thresholds не доказывают качество на корпоративном корпусе.
8. **SSO, connectors, OCR масштабирование и cross-encoder reranker** остаются за пределами текущего MVP/плана следующих фаз.

## 11. Локальный запуск и вход

Основной порядок — из корня репозитория:

```sh
uv sync --locked
pnpm --dir web install --frozen-lockfile
docker compose up -d --build --wait
docker compose exec -T api alembic upgrade head
docker compose exec -T api python -m ai_kuznica.ingestion /app/fixtures/demo/manifest.yaml
```

Web UI: `http://localhost:5173`; API docs: `http://127.0.0.1:8000/docs`; API readiness: `/health/ready`; MCP endpoint: `http://localhost:8000/mcp`. В `docs/mcp-tools.md` описана выдача bearer session для MCP. Демо-коды в отчёте намеренно не перечислены: они задаются локальными переменными `.env`.

Команды миграции и загрузки корпуса повторно применяйте согласно текущему состоянию volumes; `docker compose down` сохраняет volumes, `down -v` удаляет их и данные.

## 12. Работа с репозиторием и исследованиями

- Основная текущая ветка: `develop`. Новые ветки для этой работы не создаются.
- Значимые шаги оформляются смысловыми коммитами и пушатся в `origin/develop`.
- Любые исследования, benchmark/runs и синтетические smoke результаты размещаются в `research/<topic>/`; общий пользовательский статус — в `reports/`.
- Тесты разделяются на unit, integration, e2e, fixtures и eval по [testing strategy](../docs/architecture/testing-strategy.md). Для изменения конкретного подмодуля запускается затронутый уровень; полные suite не выдаются за пройденные без фактического запуска.

## 13. Актуальный план

Текущий шаг — **34.4: архитектура размещения и эксплуатация публичного MCP endpoint**. В этом подшаге формируется рекомендация по разделению static web и persistent API/data, требования к TLS, secrets, rate limiting и acceptance. Окончательный выбор площадки пока не сделан.

Далее по проектному плану:

1. Завершить MCP deployment/operations substeps и на выбранной площадке пройти external HTTPS client smoke.
2. Шаг 35 — shadow pilot только после подтверждения owner, ACL и version IDs источников.
3. Шаг 36 — обнаружение ответов из чатов/почты, с privacy/consent review и ACL наследованием.
4. Шаг 37 — сквозной deployment, CI/CD, migration/import, backups, rollback, demo acceptance.

Подробные критерии, зависимости и прошлые статусы: [docs/mvp-implementation-plan.md](../docs/mvp-implementation-plan.md).
