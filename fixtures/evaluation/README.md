# Синтетический корпус для оценки поиска

Корпус содержит только вымышленные регламенты. Он создан для настройки и проверки поиска отдельно от демонстрационного сценария. В каталоге — 60 документов, 96 редакций, 576 секций и 60 синтетических правил подписанта.

Состав включает похожие номера КЗ-0110 и КЗ-0111, почти одинаковые формулировки с различием в сроке, архивные и будущие редакции, два намеренно пересекающихся правила о сроке архивации, длинные пункты, Markdown-таблицы и документы с доступом только профилю `specialist`. Все документы с единственной редакцией действуют на контрольную дату. Документы `eval-policy-007` и `eval-policy-008` доступны обоим профилям, чтобы проверять совместное обнаружение конфликтующих источников.

## Повторная генерация

Генератор отказывается перезаписывать каталог с уже созданным манифестом или файлами документов. Для проверки воспроизводимости указывайте два новых каталога:

```powershell
uv run python scripts/generate_evaluation_corpus.py $env:TEMP\kuznica-eval-a
uv run python scripts/generate_evaluation_corpus.py $env:TEMP\kuznica-eval-b
Get-FileHash $env:TEMP\kuznica-eval-a\manifest.yaml
Get-FileHash $env:TEMP\kuznica-eval-b\manifest.yaml
```

В обоих отчётах ожидаются `documents=60 versions=96 chunks=576`, а SHA-256 манифеста должен совпадать: `a8621c0c749af7605a2de33f1e91168f88fced5dad98e91ca5187c7f2f367dcc`. Контрольные ID фрагментов детерминированы и образуются существующим импортёром из ID редакции и номера пункта.

## Чистый импорт

Сначала примените миграции к отдельной пустой базе PostgreSQL. Затем задайте путь к корню этого корпуса и импортируйте манифест:

```powershell
$env:DOCUMENT_FILES_ROOT = "fixtures/evaluation"
uv run alembic upgrade head
uv run python -m ai_kuznica.ingestion fixtures/evaluation/manifest.yaml
```

Импорт не включает `--index`, поэтому ему не нужны модель эмбеддингов и Qdrant. Повторный вызов проверяет идемпотентность PostgreSQL. Основное демо остаётся независимым: для него используйте `fixtures/demo/manifest.yaml` и верните `DOCUMENT_FILES_ROOT=fixtures/demo`; рекомендуется держать корпуса в разных базах, поскольку их роли документов отделены друг от друга.

## Эталонный набор и сравнение поиска

Эталонный набор находится в [`evals/retrieval/golden.json`](../../evals/retrieval/golden.json). Генератор строит 180 вопросов: 80 для настройки и 100 для отложенной проверки. В каждой части есть точные номера, парафразы, подписант, дата редакции, обязательные несколько цитат, отсутствие основания и ограниченный источник. Отложенная часть использует непересекающиеся группы документов и отдельно удерживает сценарий конфликта источников. После изменения манифеста повторно создайте набор:

```powershell
uv run python scripts/build_retrieval_golden_set.py
```

Для сравнения в отдельной базе оценки примените миграции и загрузите корпус вместе с индексом. Укажите `DATABASE_URL`, `DOCUMENT_FILES_ROOT=fixtures/evaluation`, `BGE_M3_MODEL=BAAI/bge-m3` и `QDRANT_URL`. Запустите:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://kuznica:kuznica@127.0.0.1:5432/kuznica_eval"
$env:DOCUMENT_FILES_ROOT = "fixtures/evaluation"
$env:BGE_M3_MODEL = "BAAI/bge-m3"
$env:QDRANT_URL = "http://127.0.0.1:6333"
uv run --extra retrieval alembic upgrade head
uv run --extra retrieval python -m ai_kuznica.ingestion fixtures/evaluation/manifest.yaml --index
uv run --extra retrieval python scripts/evaluate_retrieval.py --split all --mode all --output evals/retrieval/reports/baseline.json
uv run --extra retrieval python scripts/evaluate_retrieval.py --split tune --mode all --output evals/retrieval/reports/tune.json
uv run --extra retrieval python scripts/evaluate_retrieval.py --split heldout --mode all --output evals/retrieval/reports/heldout.json
```

Оценщик выполняет те же ограничения по датам и профилям доступа для каждого канала. Он сравнивает точный поиск, dense, sparse и RRF. Отчёт содержит Recall@5/10, MRR@10, покрытие обязательных цитат, полноту многосоставных ответов, проверку структурированного подписанта и p50/p95 для запросов каждой части. Время первой загрузки BGE и последующего кодирования запросов указано отдельно. Запросы к LLM не выполняются.

Снимки baseline сохранены в [`baseline.json`](../../evals/retrieval/reports/baseline.json), [`tune.json`](../../evals/retrieval/reports/tune.json) и [`heldout.json`](../../evals/retrieval/reports/heldout.json). Первый отчёт агрегирует все 180 вопросов, следующие два позволяют отдельно сравнивать настройку и отложенную проверку. Для latency используется до 100 разных запросов на канал, включая все 80 tune и все 100 heldout в отдельных отчётах.

`no_answer_empty_rate` показывает долю запросов без основания, для которых сам канал поиска не вернул ни одного кандидата. Это метрика кандидатов, а не сквозная проверка отказа генерации. `restricted_source_leak_rate` проверяет, не появился ли закрытый документ среди результатов для профиля сотрудника.

Контрольные записи: документы `eval-policy-007` и `eval-policy-008` устанавливают конфликтующие сроки архивации проекта договора — 6 и 8 рабочих дней. У `eval-policy-007` также пересекаются редакции `eval-policy-007-v2` и `eval-policy-007-v3`. Длинный пункт каждого документа — `6.1`; табличный пункт — `4.1`; контрольная пара близких номеров — `КЗ-0110` и `КЗ-0111`. ID фрагмента для `eval-policy-007-v2`, секция `6.1`: `c4187264-4f9a-5b95-a039-0a0e6f2511ad`.

Правило подписанта каждого процесса указывает на секцию `3.1` действующей на 15 ноября 2026 года редакции. Текст секции содержит название тестовой организации и роль, а правила доступны тем же профилям, что и исходный документ.
