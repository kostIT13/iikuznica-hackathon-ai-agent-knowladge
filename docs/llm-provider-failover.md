# Резервный LLM API

Основной и резервный провайдеры используют один OpenAI-совместимый контракт
Chat Completions со строгим JSON Schema. Основной провайдер задаётся через
`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. Резервный провайдер необязателен;
для включения задайте все переменные `LLM_FALLBACK_BASE_URL`,
`LLM_FALLBACK_MODEL`, `LLM_FALLBACK_API_KEY`.

Оба endpoint должны использовать HTTPS и не могут содержать userinfo, query
или fragment. Ключи передаются только в Authorization header, скрыты из
repr настроек и не записываются в логи. В локальной разработке значения
хранятся в игнорируемом `.env`; на CI используйте GitHub Actions Secrets.

## Правила переключения

- Резервный endpoint вызывается при timeout, сетевой ошибке, HTTP 429 или
  HTTP 5xx от основного.
- Отказ модели, неверный JSON/schema, неожиданный finish reason и остальные
  HTTP 4xx не запускают повтор у другого провайдера.
- Если резервный API тоже недоступен, приложение сохраняет текущий fallback:
  генерация ответа отказывается от неподтверждённого текста и возвращает
  доступные выдержки в `search_only`; поиск точных совпадений и PostgreSQL
  правила продолжают работать независимо.
- Таймаут применяется отдельно к каждому endpoint. При включённом резерве
  запрос может ждать до двух значений `LLM_TIMEOUT_SECONDS` (или настроенного
  timeout для claim review).
- Каждый запрос начинает с основного провайдера; автоматический health probe,
  circuit breaker и sticky routing не включены.

Резервный сервис получает тот же пользовательский вопрос и те же доступные
выдержки, если основной завершился сетевой/временной ошибкой или ответил 429/5xx.
Подключайте только endpoint, разрешённый для текущей категории данных. Пока
периметр проекта ограничен синтетическим корпусом. Переключение не делает
провайдера доверенным: grounding, цитаты и claim review остаются обязательными.

## Настройка

Скопируйте шаблон в локальный `.env`, сохраните основной конфиг и заполните
все три `LLM_FALLBACK_*` значения. Неполный резервный конфиг считается ошибкой,
чтобы секреты или endpoint не оставались молча выключенными. Без всех трёх
резервных переменных приложение работает как раньше с одним провайдером.

Live evaluation workflow читает резервные значения из Actions Secrets
`LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_MODEL`, `LLM_FALLBACK_API_KEY`. Для
сравнения провайдеров запускайте одинаковый synthetic eval corpus отдельно с
primary-only и dual-provider конфигурациями и сохраняйте обезличенные отчёты
в `research/live-eval/runs/`. Не записывайте ответы, ключи или исходные выдержки.

Runtime policy прошла offline-симуляцию на синтетических ответах:
primary success, fallback после 429/503, timeout и сетевого отказа, отсутствие
fallback после 400 и нарушения JSON Schema, а также ошибка при отказе обоих
endpoint. Ответ, полученный через fallback, прошёл ту же проверку structured
schema и grounding. Запросы к реальным провайдерам и credentials не использовались.
Отчёт и воспроизводимый скрипт находятся в
[`research/recovery/runs/llm-failover-simulation-20261128.json`](../research/recovery/runs/llm-failover-simulation-20261128.json)
и [`research/recovery/evaluate_llm_failover.py`](../research/recovery/evaluate_llm_failover.py).

Путь workflow при `AnswerGenerator` error возвращает найденные доступные
выдержки в `search_only`; эта деградация подтверждается кодом
`ChatWorkflow._generate`, но в данной симуляции изолированно проверялась ошибка
LLM-клиента, без запуска полного API workflow. До демо остаются live-проверка
primary-only/dual-provider конфигураций с разрешёнными credentials и запуск
качественного eval на synthetic acceptance corpus, когда он будет подготовлен.
