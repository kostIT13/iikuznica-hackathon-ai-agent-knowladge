# Локальный observability stack

Стек запускается отдельным Compose overlay и не входит в обычный `docker compose up`.
В него входят Langfuse OSS, отдельные PostgreSQL/ClickHouse/Redis/MinIO volumes,
Prometheus и Grafana. Все опубликованные порты ограничены `127.0.0.1`.

## Запуск

1. Убедитесь, что локальный `.env` создан из `.env.example`.
2. Запустите `uv run python scripts/setup_observability.py`. Скрипт добавляет только
   отсутствующие или пустые локальные секреты и не печатает их значения.
3. Запустите оба Compose файла:

   ```powershell
   docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d --build
   ```

4. Скрипт headless initialization создаёт локальную учётную запись, организацию,
   проект и API keys. Email, пароль и ключи хранятся только в игнорируемом `.env`;
   регистрация новых пользователей в локальном Langfuse закрыта.
5. Откройте Langfuse: `http://127.0.0.1:3001`. Для обычного режима оставьте tracing
   выключенным; для синтетического прогона установите `LANGFUSE_TRACING_ENABLED=true`.
   API-контейнер использует внутренний адрес
   `http://langfuse-web:3000`; для backend, запущенного вне Docker, используйте
   `http://127.0.0.1:3001`.
6. Перезапустите API после изменения `.env`:

   ```powershell
   docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d api
   ```

## Интерфейсы

- Langfuse: `http://127.0.0.1:3001`
- Grafana: `http://127.0.0.1:3003` (пользователь `admin`, пароль `GRAFANA_ADMIN_PASSWORD` из `.env`)
- Prometheus: `http://127.0.0.1:9092`
- MinIO для локальных загрузок браузера: `http://127.0.0.1:9094`; консоль: `http://127.0.0.1:9095`
- API metrics: `http://127.0.0.1:8000/metrics`

При открытии приложения через `localhost` или `127.0.0.1` ссылки на три панели
также доступны в сворачиваемом блоке «Инструменты стенда» боковой навигации.
Блок скрыт для не локальных hostname; панели не встраиваются в iframe и остаются
отдельными сервисами. Для доступа из браузера observability Compose должен быть
запущен.

Grafana datasource и dashboard provisioned автоматически. Prometheus загружает
правила для доли 5xx выше 10% и p95 выше 2,5 секунды; fired alerts доступны на
странице `/alerts` Prometheus. Для внешних уведомлений потребуется Alertmanager,
это не включено в локальный MVP.

Остановить службы, сохранив данные:

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml down
```

Не добавляйте `-v`, если нужно сохранить traces и базы. Это локальная single-host
конфигурация без HA и резервных копий. В production её нельзя публиковать напрямую;
нужны private ingress, backup и политика хранения. Для OSS self-hosted automatic
retention policy не настроена, поэтому очищайте локальные данные по правилам команды.
Langfuse application telemetry выключена через `TELEMETRY_ENABLED=false`.

## Проверка трассировки

После включения Langfuse API keys выполните только синтетический запрос к чату.
Для каждой операции trace должен содержать имя и duration, но не question, contract
text, citations, LLM input/output, raw request ID или exception message. Проверки
без реального Langfuse сервера описаны в
[`observability-langfuse-safe-tracing-20261127.json`](../../research/observability/runs/observability-langfuse-safe-tracing-20261127.json).

Compose services and health endpoints follow the [official Langfuse self-hosting
guide](https://langfuse.com/self-hosting/deployment/docker-compose), [container
health checks](https://langfuse.com/self-hosting/configuration/health-readiness-endpoints),
and [ClickHouse configuration](https://langfuse.com/self-hosting/deployment/infrastructure/clickhouse).
