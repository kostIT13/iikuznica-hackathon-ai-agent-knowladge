# Подготовка к корпоративной идентификации

Дата: 2026-11-26  
Тип: архитектурная заметка и проверка OIDC adapter options  
Источник данных: локальная схема доступа; никаких обращений к корпоративному IdP не выполнялось

## Что выделено сейчас

API авторизуется через `PrincipalResolver`, поэтому HTTP слой больше не зависит от конкретного класса демо-сессии. `Principal` хранит `session_id` отдельно от `subject_id` и групп. В домене введены `FederatedIdentity` (issuer + subject, optional email/name, групповые claims) и `GroupRoleMapping`. Групповая политика сопоставляет только заранее заданные ID-групп; неизвестная группа не создаёт доступ. Текущие demo groups отображаются в профили `employee`/`specialist`.

Cookie и `Authorization: Bearer` используют один случайный, непрозрачный токен, сохранённый как SHA-256 в БД. Срок и отзыв одинаковы для обоих transport. Неверный Authorization header не даёт перейти на cookie. `POST /api/v1/demo/logout` отзывает токен и удаляет browser cookie. ID token и access token внешнего провайдера намеренно не принимаются API как Bearer.

Миграция 0016 добавляет provider-neutral таблицу identities по уникальной паре `(issuer, subject)`. Сессия ссылается на запись identity; `active_identity()` каждый раз читает текущий профиль и группы из таблицы. Поэтому синхронизация обновлённых групп меняет разрешения всех существующих сессий, а `revoke_identity()` немедленно инвалидирует их. В дальнейшем OIDC callback, SAML broker или SCIM adapter смогут использовать `IdentityAccess.sync_groups`; unmapped identity закрывает прежний grant fail-closed.

## Вариант OIDC

Authlib Starlette client поддерживает OpenID Connect через provider discovery (`server_metadata_url`), `openid` scope, `authorize_redirect`, `authorize_access_token` и валидированный `userinfo` в ответе токена. Это подходящий заменяемый adapter после регистрации корпоративного OAuth client. Authlib использует Starlette session для временных state/nonce данных; для production следует установить сильный случайный `SESSION_SECRET_KEY`, Secure/HttpOnly cookie policy и ограниченные redirect URLs. Ссылки на официальную документацию: [Starlette OIDC client](https://docs.authlib.org/en/v1.7.1/oauth2/client/web/starlette.html), [OIDC overview](https://docs.authlib.org/en/v1.7.1/client/oauth2.html).

Попытка включить Authlib в зависимости и пересобрать `uv.lock` остановилась на DNS недоступности `pypi.org` в текущем execution environment. Поэтому пакет не добавлен в `pyproject.toml`/lock и конкретный callback не закодирован без устанавливаемой и проверяемой библиотеки. Dependency resolution понадобится повторить в окружении с доступом к package index.

SAML разумно подключать через одобренный корпоративный broker, если такой уже обслуживает приложения организации; поддержка прямого SAML SP требует отдельного решения по библиотеке, metadata rotation, audience/recipient, logout и утверждённому IdP. Этот шаг не выбирает broker без информации об инфраструктуре.

## Требования перед включением OIDC/SAML

- Issuer URL и discovery/metadata URL для dev/test/prod.
- OAuth client ID/secret, точные redirect URI, scopes и требования к PKCE.
- Claim с неизменяемым subject ID и утверждённым claim с устойчивыми group IDs (не локализованные display names).
- Таблица group ID → `employee` / `specialist`, поведение при нескольких/неизвестных группах и процесс отзыва членства.
- Нужны ли provider-initiated logout, refresh token, back-channel logout либо SCIM/webhook для отзыва групп активных сессий.
- Утверждённый срок сессии и `SESSION_SECRET_KEY` lifecycle/rotation.

Сами данные пользователя нужно индексировать по паре `(issuer, subject)`, а не email; email и display name изменяемы. Запросы к защищённым ресурсам должны повторно разрешать текущие grants, чтобы отозванный group membership закрывал уже сохранённые citations/runs.

## Ограничение текущей реализации

Этот коммит не подключает внешний login: нет IdP URL, client registration, group claim или реального sync механизма. Сейчас группы в `Principal` демонстрационные; `GroupRoleMapping` — чистое domain policy, не подключённое к IdP. Bearer принимает только активный token нашей server-side сессии. SSO и моментальный групповой отзыв остаются будущими подмодулями шага 21 после получения provider contract.
