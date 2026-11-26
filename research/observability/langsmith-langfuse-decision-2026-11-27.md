# Выбор LLM observability: LangSmith и Langfuse

Дата проверки: 2026-11-27. Проверены официальные pricing/docs страницы поставщиков.

## Вывод

LangSmith не является полностью платным: официальный Developer plan включает одно бесплатное место и 5 000 base traces в месяц. У base traces указано хранение 14 дней; дальнейшее использование тарифицируется по плану и usage. Для прототипа этого может хватить, однако команда/объём и облачная обработка зависят от внешних условий сервиса.

Для проекта выбрана self-hosted редакция Langfuse OSS: основные возможности распространяются по MIT и self-host доступны без usage fee. При этом бесплатна лицензия/программное обеспечение, а ресурсы сервера, диска, backups и обслуживание остаются ответственностью проекта. Официальная Compose-инструкция описывает стек нескольких сервисов; локальный single-VM вариант предназначен для проверки, без HA, горизонтального масштабирования и готового backup-механизма.

## Решение для репозитория

- Прямая observability SDK зависимость заменена с `langsmith` на `langfuse`.
- `langsmith` может остаться транзитивно установленным через LangGraph; приложение не выбирает его как trace backend и явно выключает автоматический LangGraph/LangSmith export.
- Трассировка выключена по умолчанию. Для opt-in требуются `LANGFUSE_TRACING_ENABLED=true`, `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` и `LANGFUSE_SECRET_KEY`.
- Инструментация создаёт только ручные observations. Ни LangGraph callback handler, автоматически снимающий данные узлов, ни `@observe`-decorator с автоматическим capture не используются.
- В observations передаются только стабильное имя операции, безопасные component/outcome метаданные и тип исключения. `input`, `output`, prompt, тексты договора/регламента, цитаты, ключи и exception message не передаются.
- Request ID связывается с Langfuse trace через SHA-256-derived W3C trace ID; сырой request ID не экспортируется.
- В текущем изменении SDK-контракт проверен mock-тестами без сетевого exporter. Запуск реального Langfuse container и browser acceptance отложены на 30.5.

## Официальные источники

- [LangSmith pricing: Developer plan и free allowance](https://www.langchain.com/pricing) — 1 бесплатное место и 5k base traces/month; [retention FAQ](https://www.langchain.com/pricing#faq) — base traces до 14 дней.
- [Langfuse self-hosted pricing](https://langfuse.com/pricing-self-host) — бесплатный MIT OSS core и self-hosting.
- [Langfuse Docker Compose self-hosting](https://langfuse.com/self-hosting/deployment/docker-compose) — состав локальной/VM установки и ограничения Compose.
- [Langfuse Python tracing instrumentation](https://langfuse.com/docs/observability/sdk/instrumentation) — ручные observations и отсутствие input/output, если их не передавать.
