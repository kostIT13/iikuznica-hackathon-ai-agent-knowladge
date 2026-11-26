# Исследования и результаты

Сюда сохраняем все исследовательские материалы проекта: заметки, гипотезы, benchmark-наборы, отчёты экспериментов, результаты прогонов и измерения производительности. Это общее место для исследований по всем модулям, не только для поиска.

## Правила хранения

- Новый прогон оформляется отдельным файлом под `research/<тема>/runs/`. Имя содержит время UTC и краткое название эксперимента.
- В новых отчётах указываются дата запуска, commit SHA, набор данных и его контрольная сумма, модель и ревизия, параметры прогона, метрики и измерения задержки.
- Промежуточные заметки и выводы сохраняются рядом с результатами в каталоге соответствующей темы.
- В `research/` не помещаются секреты, `.env`, персональные данные или настоящие внутренние документы. Для оценок используем синтетические материалы.
- Исходный код генераторов и оценщиков остаётся в `scripts/`, а фикстуры приложения — в `fixtures/`. Созданные исследовательские наборы и результаты хранятся здесь.

## Retrieval

- [Эталонный набор](retrieval/golden.json)
- [Общий baseline](retrieval/runs/baseline.json)
- [Tune baseline](retrieval/runs/tune.json)
- [Heldout baseline](retrieval/runs/heldout.json)
- [Пороги CI-регрессии](retrieval/regression-thresholds.json)
- [Исследование структурных чанков](retrieval/structured-chunking.md)
- [Структурный прогон корпуса](retrieval/runs/chunking-20261125T161412914650Z.json)
- [Проверка готовности reranker](retrieval/reranker-feasibility.md)
- [Reranker feasibility run](retrieval/runs/reranker-feasibility-20261125T171000Z.json)

Оценщик retrieval по умолчанию создаёт новый отчёт в `research/retrieval/runs/`. Каждый запуск сохраняется отдельно и не перезаписывает предыдущий. С этого изменения отчёт также указывает commit и версию корпуса.

Live evaluation запускается по расписанию или вручную в GitHub Actions. Он использует только синтетический демо-корпус; итоговые отчёты без секретов сохраняются как CI artifact и локально — в `research/live-eval/runs/`. Для включения live-вызовов нужны GitHub secrets `LLM_BASE_URL`, `LLM_MODEL` и `LLM_API_KEY`. Если конфигурации нет или провайдер недоступен, это записывается отдельно и не считается регрессией retrieval-качества.

## Ingestion

- [Техническое исследование импорта DOCX/PDF/OCR через Docling](ingestion/docling-integration.md)
- [Smoke-run Docling на synthetic DOCX, PDF и OCR scan](ingestion/runs/docling-fixtures-20261126T080100Z.json)

## Project scope

- [Структурная оценка новых регламентов и критериев хакатона](project-scope/source-material-assessment.md)
- [Проектирование acceptance corpus](project-scope/acceptance-corpus-design.md)

## Processes

- [Извлечение черновиков нумерованных этапов](processes/stage-extraction.md)
- [Архитектура process graph и deterministic stage answers](processes/process-graph-design.md)
- [Provenance и безопасная дедупликация](processes/document-provenance-and-deduplication.md)

## Identity

- [Подготовка к корпоративной идентификации, identity store и OIDC adapter](identity/sso-integration-readiness.md)

## Compose

- [Сборка и smoke-run полного Compose-стенда](compose/runs/full-stack-20261126T085600Z.json)

## Metadata

- [Извлечение кандидатов метаданных](metadata/document-metadata-extraction.md)
- [Сквозная проверка метаданных и результаты LLM smoke](metadata/runs/metadata-e2e-20261126T050855Z.json)
- [Совместимость Qwen structured output](metadata/runs/qwen-structured-output-compat-20261126T073421Z.json)
- [Успешный Qwen extraction и API round-trip](metadata/runs/metadata-live-20261126T074524Z.json)
- [Неподтверждённый browser smoke рабочего места метаданных](metadata/runs/metadata-ui-smoke-20261126T094523Z.json)

## Agent

- [Проверка привязки утверждений к цитатам](agent/grounded-claim-verification.md)
- [Synthetic held-out набор проверки утверждений](agent/claim-verification-heldout.json)
- [Claim review holdout набор](agent/claim-review-holdout.json)
- [Claim review post-hardening acceptance набор](agent/claim-review-post-hardening.json)
- [Claim review final holdout](agent/claim-review-final-holdout.json)
- [Первый прогон проверки утверждений](agent/runs/claim-verification-20261125T162641Z.json)
- [Live review: timeout на 3 секундах](agent/runs/claim-review-live-20261125T163746Z.json)
- [Live review: structured response не распознан](agent/runs/claim-review-live-20261125T163843Z.json)
- [Live review с диагностикой стадии ошибки](agent/runs/claim-review-live-20261125T164015Z.json)
- [Live review post-hardening](agent/runs/claim-review-live-20261125T164742Z.json)
- [Первый прогон набора финальной проверки](agent/runs/claim-review-live-20261125T164907Z.json)
- [Повтор после расширения маршрутизации](agent/runs/claim-review-live-20261125T164948Z.json)

## Intent routing

- [Реализация и результаты](agent/intent-routing.md)
- [Набор парафраз для маршрутизации](agent/intent-routing-set.json)
- [Первый live-прогон intent routing](agent/runs/intent-routing-20261125T170316Z.json)
