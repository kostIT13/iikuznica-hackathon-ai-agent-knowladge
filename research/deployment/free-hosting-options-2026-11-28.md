# Бесплатный полный деплой: проверка вариантов

Дата исследования: 2026-11-28
Цель: найти способ запустить весь синтетический демо-стенд ИИ Кузницы без регулярной оплаты.

## Вывод

Наиболее реалистичный бесплатный вариант — одна VM Oracle Cloud Infrastructure (OCI) Always Free на ARM64, внутри которой Docker Compose поднимет React/Nginx, FastAPI, PostgreSQL и Qdrant. Это позволяет сохранить текущую модульную схему проекта и не зависеть от нескольких free-tier провайдеров.

Это **бесплатный демо-хостинг с ограничениями**, а не SLA-хостинг. Сначала нужно подтвердить ARM64-сборку API и получить доступную VM в home region OCI. В качестве входного условия нужно завести аккаунт OCI; при регистрации Oracle может потребовать телефон и карту, но документация утверждает, что карта не списывается, пока аккаунт не переведён на платный план.

## Почему не managed free tiers

- Render Free даёт веб-сервису 512 MB RAM, тогда как проект включает CPU-эмбеддер BGE‑M3. Бесплатная Render PostgreSQL истекает через 30 дней, а persistent disks доступны платным сервисам. Для надёжного постоянного стенда этого недостаточно.
- Qdrant Cloud Free: 0.5 vCPU, 1 GB RAM и 4 GB диск; кластер засыпает после недели без использования и может быть удалён после четырёх недель без активности.
- Supabase Free PostgreSQL ограничен 500 MB базы и может приостанавливаться при низкой активности за неделю.
- Hugging Face Spaces: бесплатен Static SDK, но Docker Space требует PRO (персональный аккаунт) либо Team/Enterprise (организация).

## Предлагаемая топология

```text
Internet
  └─ HTTPS reverse proxy (Caddy)
       └─ React static frontend (Nginx)
            └─ FastAPI + MCP + BGE‑M3
                 ├─ PostgreSQL 17
                 └─ Qdrant 1.15.5
```

Все четыре прикладных сервиса и их постоянные данные располагаются на одной OCI VM. PostgreSQL и Qdrant не публикуют порты наружу. Публичны только SSH (предпочтительно только по ключу), HTTP и HTTPS. Для первого демо можно использовать динамический DNS-хост на выданном IP либо позднее подключить собственный домен. Секреты хранятся только на VM в закрытом `.env`.

## Ресурсы и ограничения OCI Always Free

Официальная документация на дату исследования описывает для новых Always Free tenancy лимит Ampere A1: в сумме 1,500 OCPU-hours и 9,000 GB-hours в месяц, то есть до 2 OCPU и 12 GB RAM при непрерывной работе. Также указано 200 GB общего Block Volume и 20 GB Object Storage в home region. Для Compute требуется home region; при отсутствии свободной ёмкости создание VM может быть временно невозможно.

Oracle может изымать Always Free VM при низкой утилизации за 7-дневный период (CPU p95 <20%, сеть <20%, память <20% для A1). Для этой модели держать эмбеддер загруженным может помочь пересечь порог памяти, но это **не гарантия** сохранения VM и не замена резервным копиям.

## Технический риск перед выбором

- VM OCI Ampere — ARM64. `python:3.12-slim`, Node/Nginx, PostgreSQL и Qdrant должны собираться/запускаться на ARM64, но это нужно проверить реальным Docker build и smoke-запуском.
- `uv.lock` содержит ARM64 wheel PyTorch CPU, что является хорошим знаком, однако проверка всех runtime-зависимостей и времени прогрева BGE‑M3 ещё обязательна.
- После рестарта BGE‑M3 может скачиваться заново, если cache directory не находится на постоянном томе. В production Compose нужно направить кэш модели на долговечный volume.
- Один бесплатный сервер — единая точка отказа. Не обещать непрерывную доступность; сделать инструкции перезапуска и резервную копию синтетических данных.
- Не открывать PostgreSQL/Qdrant наружу; добавить ограничение частоты выдачи демо-сессии на reverse proxy; оставить в публичном окружении только синтетический корпус.

## Требуемые действия владельца аккаунта

1. Создать OCI Free Tier аккаунт и выбрать home region с доступностью Ampere A1.
2. Создать VM.Standard.A1.Flex в рамках Always Free: максимум 2 OCPU / 12 GB RAM, Ubuntu ARM64, boot volume в пределах общих бесплатных 200 GB.
3. Создать SSH-ключ локально и добавить публичную часть в VM; не отправлять приватный ключ в чат.
4. Разрешить входящие TCP 22, 80 и 443 в OCI Network Security List/Firewall; остальные порты закрыть.
5. Передать адрес VM и локальный SSH alias (или запускать команды установки на VM самостоятельно по нашей инструкции).
6. Добавить LLM API key и два новых демо-кода на сервере, не в Git. При желании получить HTTPS без покупки домена, настроить бесплатный DNS-алиас; для стабильного красивого URL нужен собственный домен.

## Источники (официальные)

- OCI Always Free resources, квоты/регионы/idle reclamation: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- OCI Free Tier и требования регистрации: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm
- Render free services и 30-дневный срок PostgreSQL: https://render.com/docs/free
- Render persistent disks доступны paid web/private/worker services: https://render.com/docs/disks
- Qdrant Cloud tiers/lifecycle: https://qdrant.tech/documentation/cloud/
- Supabase Free pausing: https://supabase.com/docs/guides/platform/free-project-pausing
- Hugging Face Spaces SDK requirements and hardware: https://huggingface.co/docs/hub/spaces-overview
- PyTorch release support matrix включает Linux aarch64 wheels: https://github.com/pytorch/pytorch/blob/main/RELEASE.md

## Проверенная альтернатива для публичного URL

Cloudflare Quick Tunnel бесплатен и не требует домена, однако официально не имеет uptime guarantee, меняет hostname при перезапуске и не поддерживает Server-Sent Events. В проекте чат использует SSE, поэтому Quick Tunnel не подходит для полного рабочего демо; для него нужен прямой HTTPS endpoint или постоянный именованный Cloudflare Tunnel с доменом.

Источник: https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/

## Implementation status (2026-11-28)

- Added `deploy/oci/compose.yaml` for the four-app stack plus Caddy, with Postgres/Qdrant on an internal data network and no host-published API/database ports.
- Added fixed-IP Nginx real-IP handling, session/API/MCP per-source-IP rate limits, and no-buffer proxying for SSE/MCP. FastMCP host/origin protection is enabled with the configured public hostname.
- Added an ARM64 GitHub Actions image build so PyTorch/FlagEmbedding and the frontend container can be validated without the local Docker daemon.
- `docker compose config --quiet` passed with template values. The Docker daemon on the development machine is not available, so local image builds, Nginx runtime startup, ARM inference, and public TLS remain unverified.
- No OCI resources have been created. The account owner must create the Always Free VM and add an SSH key before remote deployment can start.
