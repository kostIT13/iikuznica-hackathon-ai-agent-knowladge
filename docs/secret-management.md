# Секреты: локальная разработка и CI

## Локальный Compose

- Скопируйте `.env.example` в `.env`. Файл `.env` и варианты `.env.*` исключены
  из Git и обоих Docker build contexts; не вставляйте ключи в Compose YAML,
  Dockerfile, shell history или tracked docs.
- Основной и резервный LLM API keys передаются только backend-контейнеру через
  `env_file`. Резервный API включается только при заполнении всех трёх
  `LLM_FALLBACK_*` переменных.
- По умолчанию PostgreSQL использует `kuznica`/`kuznica` только для локального
  demo Compose; опубликованный порт привязан к `127.0.0.1`. Это не production
  пароль. Для нового локального окружения можно задать URL-safe `POSTGRES_PASSWORD`
  и соответствующий `DATABASE_URL` в `.env`. Смена переменной не меняет пароль
  роли внутри существующего named volume: для ротации требуется отдельно
  изменить пароль роли PostgreSQL и согласованно обновить конфигурацию.
- `uv run python scripts/setup_observability.py` генерирует случайные секреты
  локального Langfuse/Grafana в `.env` и не печатает значения. Запускайте его
  только после создания `.env` из шаблона.
- `.gitignore` исключает локальные secret/certificate-файлы и `/backups/`;
  `.dockerignore` не отправляет их в build context. Проверяйте, что новые типы
  локальных credentials добавляются в оба правила.

## GitHub Actions

Live evaluation читает `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` и необязательные
`LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_MODEL`, `LLM_FALLBACK_API_KEY` из GitHub
Actions Secrets. GitHub Secrets передаются только шагу запуска synthetic demo
API, которому они нужны; checkout, Docker Compose, миграции и импорт корпуса не
получают API credentials. Не помещайте секреты в workflow outputs, artifacts,
командную строку или диагностические отчёты. Для pull requests из fork GitHub
не выдаёт secrets; live evaluation запускается вручную или по расписанию в
доверенном репозитории.

## Граница готовности

Это настройка локального hackathon/demo стека и GitHub Actions. Для выбранного
будущего хостинга deployment secrets должны перейти в secret manager платформы;
здесь не создаются production credentials и не выбирается провайдер хостинга.
