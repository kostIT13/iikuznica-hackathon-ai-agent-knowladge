# Структура и уровни тестирования

Тесты группируются сначала по уровню, затем по модулю продукта. Это показывает стоимость запуска и нужные зависимости, а модуль внутри уровня помогает найти владельца поведения.

## Целевое дерево

```text
tests/
  unit/<module>/
  integration/<adapter-or-module>/
  e2e/api/
  fixtures/
    builders.py
    factories.py
    data/
web/tests/
  unit/<feature>/
  e2e/<user-journey>.spec.ts
evals/<capability>/
fixtures/{demo,evaluation,ingestion}/
research/<topic>/runs/
```

Корневые `fixtures/demo`, `fixtures/evaluation` и `fixtures/ingestion` — управляемые корпуса приложения, а не Python helpers. Тестовые builders/factories и небольшие изолированные данные размещаются под `tests/fixtures`; большие корпуса остаются в корневом `fixtures/`, чтобы их могли использовать импортёр, eval-скрипты и CI.

## Уровни

- **Unit** (`tests/unit/<module>`): одна domain policy или application функция; без PostgreSQL, Qdrant, сети и внешних процессов. Интеграции заменяются портами/fakes.
- **Integration** (`tests/integration/<adapter-or-module>`): реальные границы модулей — SQLAlchemy/PostgreSQL, Qdrant, filesystem/parser, FastAPI route плюс persistence. Провайдер LLM подменяется `httpx.MockTransport`, если проверяется не сам сетевой контракт.
- **API E2E** (`tests/e2e/api`): полный HTTP путь до ответа с миграциями, сервисами и синтетическим корпусом. Оставляем небольшое число критических контрактов и проверок ACL.
- **Browser E2E** (`web/tests/e2e`): пользовательский journey через Playwright: UI, API, профиль, цитаты и ошибки. Не дублируем здесь каждый unit-вариант.
- **Evaluation** (`evals/<capability>`): эталонные вопросы, ожидаемые статусы, evidence и lifecycle-сценарии. Evaluation измеряет качество поведения и не содержит helper-код. Результаты запусков храним в `research/<topic>/runs/`.
- **Fixtures** (`tests/fixtures` и корневой `fixtures/`): детерминированные синтетические данные и reusable factories. Не хранить здесь секреты или неразрешённые документы.

## Именование и запуск

- Python-файлы называют по поведению: `test_<behavior>.py`; тип уже виден в каталоге. Playwright-файлы называют по journey: `<journey>.spec.ts`.
- Новые Python-тесты помечаются pytest markers `unit`, `integration` или `e2e`; каталог и marker должны совпадать. Закрытый список markers регистрируется в `pyproject.toml`.
- Базовый локальный цикл — unit и статические проверки. Изменение адаптера добавляет integration-набор его модуля; критический пользовательский путь — соответствующий E2E. Все уровни доступны общей команде pytest и `pnpm --dir web test:e2e`.
- Общие fixtures добавляются только при повторном использовании. Узкие фикстуры оставляются рядом с модулем/уровнем.
- Если файл смешивает уровни с разными зависимостями, сначала разделить его по уровням, затем переносить. Не классифицировать целый смешанный файл по преобладающему типу.

## Переход существующих тестов

Существующий backend-набор пока сгруппирован по доменам в `tests/<domain>/`; несколько файлов смешивают быстрые проверки с database-интеграцией. Browser E2E находятся в `web/tests/`. Переносим по одному доменному срезу при первом содержательном изменении соответствующей области: классифицируем отдельные проверки, разделяем смешанные файлы, обновляем нужные CI-пути и выполняем затронутый уровень. Массовое переименование без изменения кода не делаем.

Для quality lifecycle unit-проверки находятся в `tests/unit/quality`, проверки PostgreSQL adapter и capture → publish → exact repeat — в `tests/integration/quality`, а пользовательский сценарий — в `web/tests/e2e`. Ожидаемые outcomes держим в `evals/quality`; `quality-lifecycle.json` — acceptance corpus, а не автоматический runner. Прогоны: [quality lifecycle](../../research/quality/runs/quality-lifecycle-tests-20261126.json) и [synthetic demo acceptance](../../research/acceptance/runs/synthetic-demo-e2e-20261126.json).
