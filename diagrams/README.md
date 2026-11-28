# Диаграммы проекта

Диаграммы хранятся как исходники Mermaid, чтобы их можно было просматривать и обновлять без специализированного редактора. Основное описание проекта и встроенные диаграммы находятся в корневом [README](../README.md).

| Файл | Что показывает |
| --- | --- |
| [`system-architecture.mmd`](system-architecture.mmd) | Компоненты, хранилища, внешний LLM API, MCP и наблюдаемость. |
| [`question-lifecycle.mmd`](question-lifecycle.mmd) | Путь запроса от сессии до SSE ответа, цитат или безопасного fallback. |
| [`ingestion-publication.mmd`](ingestion-publication.mmd) | Проверка манифеста, chunking и публикация PostgreSQL/Qdrant. |
| [`module-boundaries.mmd`](module-boundaries.mmd) | Направление зависимостей между UI, transport, use cases, domain и adapters. |
| [`local-deployment.mmd`](local-deployment.mmd) | Основной Compose стек и независимый observability overlay. |

Диаграммы отражают текущую реализацию на 28 ноября 2026 года; они не обозначают незапущенный production deployment.
