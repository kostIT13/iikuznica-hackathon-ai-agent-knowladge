# Извлечение кандидатов метаданных

Дата: 2026-11-26

Статус: пункт 16 в работе; готовы extraction contract/service, идемпотентный PostgreSQL draft persistence, CLI, specialist read API, API экспертного решения и применения, а также UI рабочего места эксперта. Live extraction и локальный CLI → PostgreSQL → API round-trip с настроенным Qwen endpoint теперь прошли на synthetic fixture.

## Задача

Извлекать из уже разобранных страниц тип документа, номер, даты действия, статус и ссылку `replaces`, сохраняя основание для последующей проверки человеком. Извлечённые значения не должны напрямую влиять на опубликованную редакцию.

## Текущий срез

- `metadata/domain/candidates.py` задаёт строгую Pydantic-схему. Каждое значение включает confidence, точную цитату и номер страницы. Если поле не найдено, разрешён только `value=null`, без evidence и с нулевой confidence.
- После ответа модели сервер проверяет, что цитата находится на странице с указанным locator. Нормализация только схлопывает пробелы и регистр; текст цитаты не генерируется сервером.
- `metadata/extraction/service.py` отправляет страницы через существующий Chat Completions API-клиент со строгой JSON Schema. В промпте содержимое документа обозначено как недоверенные данные. Ограничение входа: не более 40 страниц и 48 000 символов; чрезмерный файл отклоняется, а не обрезается незаметно.
- Результат extraction включает имя модели, latency и token usage для будущего аудита/сравнения. Confidence приходит от LLM и не считается калиброванной вероятностью.
- `metadata_candidates` связывает предложение с опубликованной редакцией и SHA-256 оригинала, версиями prompt/schema, именем модели и состоянием review. Уникальность по версии+хешу+модели+prompt+schema сохраняет первый результат для конкретной конфигурации и делает повтор идемпотентным.
- CLI `kuznica-metadata VERSION_ID` получает исходник только из корня документов, сверяет хеш до и после parsing, затем вызывает configured LLM API. Текст документа передаётся в API; команда сообщает об этом в help.
- `GET /api/v1/metadata-candidates` отдаёт только pending-кандидаты specialist для версий, опубликованных и доступных его ACL-профилю. Нет записи в `documents`/`document_versions`; чтение draft не меняет официальные данные.
- `PUT /api/v1/metadata-candidates/{candidate_id}/decision` принимает `approve` с полным проверенным draft либо `reject` с пояснением. Approval повторно читает original, проверяет fingerprint и точное наличие всех цитат на страницах; reviewed draft хранится отдельно, исходное предложение остаётся неизменным.
- Reviewer ID — хеш сессии, время и пояснение сохраняются; update атомарен, требует pending-state, specialist ACL и совпадения source hash в PostgreSQL. Повторное/параллельное решение получает конфликт.
- Добавлены миграции Alembic 0008 и 0009. Перед первым запуском CLI/API необходимо применить миграции.
- Маршруты решения и применения проверяют профиль specialist и ACL; ответы используют `Cache-Control: no-store`. Review хранит решение отдельно; явный apply переводит approved candidate в `applied`.
- Apply в одной транзакции меняет только присутствующие в reviewed draft поля текущей редакции (даты, тип, номер, статус, `replaces`) и создаёт уникальный audit snapshot с before/after, source hash, reviewer session hash и временем. Повтор запроса возвращает существующий snapshot.
- Внутренняя ссылка `replaces` принимается только как ID опубликованной версии того же документа. Если редактор не разрешил её вручную, всё применение отклоняется, а остальные поля не применяются частично.
- Номер хранится на уровне редакции и используется citations, conflicts и exact retrieval с fallback на номер документа из legacy registry.
- Статус и тип сохраняются как метаданные версии, но пока не меняют фильтрацию поиска; для этого нужна согласованная доменная семантика.
- UI в `web/src/features/metadata/` разделяет pending и approved очереди. Эксперт редактирует reviewed draft, evidence и привязку `replaces` к опубликованной редакции; переход на `#page=N` добавляется для PDF. Подтверждение и применение остаются разными действиями.
- Employee не видит вкладку экспертной проверки; backend дополнительно ограничивает candidate list и actions профилем specialist и ACL.

## Проверки

- Базовый extraction-срез ранее прошёл 7 целевых unit-проверок. Persistence, миграции, CLI, review и применение в этом срезе отдельно не тестировались.
- Сквозной запрос к LLM API не запускался. При попытке локальной async MockTransport проверки Windows asyncio завис на создании loopback socketpair внутри sandbox, поэтому extraction adapter не получил сквозного теста в этом окружении. Общий строгий LLM-клиент имеет отдельные provider tests.
- **2026-11-26:** миграции применены до `0010 (head)`; импортированы 15 demo-документов, 18 редакций и 18 фрагментов. `tests/metadata` и `tests/ingestion/test_docling_parser.py`: 13 passed. Ruff, TypeScript typecheck и `git diff --check` прошли.
- **API smoke без LLM:** на синтетическом кандидате подтверждены specialist-only ACL (employee получает 403), обе очереди, проверка evidence при approval, явное применение, аудит, идемпотентный повтор и выдача применённых метаданных в истории версии. Smoke-кандидаты и изменённые ими поля удалены/восстановлены по before snapshot.
- **Live LLM smoke:** на синтетической редакции `agency-policy-2026-01.md` запросы с бюджетами 900, 1800 и 3000 токенов завершались `finish_reason_length`; один запуск с исходным 8-секундным лимитом дал `timeout`. Минимальная строгая JSON Schema прошла за 752 мс и 62 completion tokens, но короткий synthetic input с полной metadata-схемой при 3000 токенах завершился `finish_reason_length`. Явный top-level `enable_thinking=false` также не устранил усечение. Pending-кандидат не создан. Бюджет extraction поднят до 3000 в коммите `ff3dfb5`; это пока не решило проблему.
- В настройках добавлены необязательные `LLM_METADATA_ENABLE_THINKING` и `LLM_METADATA_THINKING_PARAMETER`. Последняя поддерживает `enable_thinking` и `chat_template_kwargs`; default оставлен совместимым с прежним поведением. CLI теперь показывает `failure_stage`, не печатая тело ответа или конфигурационные секреты.
- **Гипотеза по модели:** в `.env` указан `qwen3.8-flash-next`. Документация Qwen указывает, что Qwen 3.8 по умолчанию использует thinking и `max_completion_tokens` ограничивает reasoning вместе с ответом ([Chat Completions API](https://help.aliyun.com/en/model-studio/qwen-api-via-openai-chat-completions)). Документация SGLang для точной модели Qwen3.8-Flash-Next передаёт переключатель через `chat_template_kwargs.enable_thinking` ([SGLang Qwen3.8-Flash-Next](https://github.com/sgl-project/sglang/blob/main/docs/cookbook/autoregressive/Qwen/Qwen3.8-Flash-Next.mdx)). Поскольку настроенный endpoint кастомный и его сервер неизвестен, несоответствие параметра — рабочая гипотеза, а не подтверждённая причина.
- Контрольный live-запрос с `chat_template_kwargs` к настроенному endpoint **не выполнен**: автоматическая проверка безопасности отклонила передачу document-derived данных в непроверенный custom endpoint. Для продолжения нужен явный выбор/подтверждение endpoint для synthetic-only прогона.
- **2026-11-26, после явного разрешения пользователя:** `LLM_METADATA_ENABLE_THINKING=false` вместе с `LLM_METADATA_THINKING_PARAMETER=chat_template_kwargs` дали schema-valid extraction для опубликованной synthetic редакции. CLI сохранил pending candidate с ожидаемым fingerprint. Затем локальный API smoke прошёл employee 403, specialist approval с проверенными цитатами, approved очередь, отдельный apply, before/after audit, идемпотентный replay и чтение обновлённых метаданных версии. Кандидат и application audit удалены, исходные поля редакции восстановлены. Переменные провайдера добавлены в локальный игнорируемый `.env`; ключ и URL не выводились и не коммитились. Подробности: [Qwen metadata live run](runs/metadata-live-20261126T074524Z.json).
- Настоящее преобразование DOCX/PDF/OCR не запускалось: optional dependency Docling отсутствует в локальном `.venv`. Шесть parser contract-тестов используют подменённый converter и не являются оценкой качества OCR.
- Подробная запись с параметрами, fingerprint fixture и ограничениями: [metadata E2E run](runs/metadata-e2e-20261126T050855Z.json).

## Следующий этап

1. Установить optional `document-parsing` зависимости и провести реальный import DOCX, текстового PDF и русского скана; отдельно зафиксировать качество OCR, а не только факт конвертации.
2. Пройти следующий pending candidate через браузерный UI; проверить просмотр оригинала, редактирование evidence, обновление после approve/apply, повторный вход и stale-source сценарий. Добавить стабильные integration-тесты для выполненного API-smoke.

Ограничения OCR-источника описаны отдельно в [исследовании Docling](../ingestion/docling-integration.md).
