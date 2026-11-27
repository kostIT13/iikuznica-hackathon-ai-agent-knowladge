# Изолированная репетиция восстановления

`scripts/recovery/restore_demo.py` восстанавливает PostgreSQL и Qdrant в
отдельный Compose-проект. Он создаёт собственные именованные тома на отдельном
проектном namespace; рабочие `ai-kuznica-postgres_data` и
`ai-kuznica-qdrant_data` не подключаются. Порты репетиции — PostgreSQL `55432`,
Qdrant `16333`, API `18000`; они доступны только через loopback.

## Снять согласованную пару

У PostgreSQL и Qdrant нет общей транзакции. Перед снятием пары остановите API и
все CLI/worker процессы, которые индексируют документы, и дождитесь завершения
активных операций записи:

```powershell
docker compose stop api
uv run --locked --env-file .env python scripts/backup_postgres.py --docker-compose
uv run --locked --env-file .env python scripts/backup_qdrant.py
docker compose start api
```

Если `DATABASE_URL` не задан, Compose-режим PostgreSQL backup берёт пароль из
`POSTGRES_PASSWORD` в `.env` (либо использует стандартный `kuznica`). Сохраните
идентификаторы обеих папок `backups/postgres/<id>` и `backups/qdrant/<id>`.

## Восстановить и проверить

Перед запуском убедитесь, что Docker Engine доступен, а порты 55432, 16333 и
18000 свободны:

```powershell
uv run --locked --env-file .env python -m scripts.recovery.restore_demo `
  --postgres-backup backups/postgres/<postgres-id> `
  --qdrant-backup backups/qdrant/<qdrant-id>
```

Скрипт требует, чтобы целевые тома были пустыми; если названный проект уже
содержит данные, восстановление прекращается. Он проверяет архивы, загружает
PostgreSQL dump через `pg_restore --no-owner --no-acl`, сверяет revision и
применяет актуальные Alembic миграции, если backup создан старой версией,
восстанавливает каждый Qdrant snapshot и сопоставляет все PostgreSQL
`chunk_id/version_id` с точками Qdrant. Дополнительные Qdrant точки допустимы
только если их `version_id` отсутствует в восстановленной БД и поэтому они вне
области поиска этой БД. Скрипт также проверяет dense self-query и API smoke для
цитат/ACL на synthetic demo данных. API работает в exact режиме без модели и
не вызывает LLM API.

Успешный или неуспешный запуск записывается в
`research/recovery/runs/restore-drill-<project>.json`. Изолированный Compose
проект сохраняется для осмотра; после проверки удалите только проект,
напечатанный скриптом:

```powershell
docker compose --project-name <project> -f deploy/recovery/docker-compose.yml down -v
```

Не подставляйте имя рабочего проекта `ai-kuznica`. Не применяйте restore к
активной базе или Qdrant. Папки исходных backup остаются локальными,
игнорируются Git и не шифруются.
