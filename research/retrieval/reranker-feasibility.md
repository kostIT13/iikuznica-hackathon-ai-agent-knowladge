# Проверка готовности к оценке reranker

Дата: 2026-11-26
Статус на 2026-11-27: reranker не реализован и не включён. После переиндексации
синтетического корпуса с chunking v3 доступен свежий heldout baseline; старые
значения ниже архивированы как историческая оценка до structured chunking.

## Отправная точка

Исторический heldout baseline до structured chunking использовал 100 запросов из
набора 180 и revision BGE‑M3 `5617a9f61b028005a4858fdac845db406aefb181`. RRF
получил MRR@10 **0,5383**, Recall@10 **0,6937**, p95 **408,65 ms**. Его исходный
отчёт и категориальные результаты сохранены в
[архивном baseline](runs/heldout-pre-structured-chunking.json); использовать их
как текущую точку сравнения нельзя.

Новый baseline построен на chunking v3 с теми же 100 heldout запросами: RRF MRR@10
**0,5694**, Recall@10 **0,7937**, p95 **466,62 ms**, ACL leak rate **0**. Свежий
отчёт: [heldout v3](runs/heldout.json); переиндексация и версия chunks:
[indexing run](runs/retrieval-indexing-20261127.json). По принятому в плане порогу
прироста MRR минимум **0,05** целевой MRR для reranker теперь **0,6194**, либо
нужно исправить как минимум два сложных случая при добавке к p95 не выше **1 s**.

Порог из плана: reranker можно включить, если MRR@10 растёт минимум на **0,05** либо исправляются минимум два сложных случая; добавка к p95 должна быть не больше **1 секунды**. Для этого baseline целевой MRR@10 — **0,5883** или выше, либо доказанный выигрыш на двух сложных случаях при приемлемом CPU/p95.

## Проверка среды

1. `uv run --no-sync --env-file .env scripts/evaluate_retrieval.py --split heldout --mode rrf --latency-samples 50` завершилась до benchmark: `BGE_M3_MODEL` не задан.
2. Повтор с временным `BGE_M3_MODEL=BAAI/bge-m3` не смог загрузить закреплённую ревизию: локального snapshot нет, DNS для `huggingface.co` недоступен.
3. Docker CLI не подключился к `dockerDesktopLinuxEngine` (permission denied), поэтому доступность PostgreSQL/Qdrant не подтверждена.
4. В окружении установлен `FlagEmbedding 1.4.2`, но weights `BAAI/bge-reranker-v2-m3` отсутствуют. Официальная карточка модели указывает размер около **2,29 GB** и API `FlagReranker.compute_score`; см. [модель](https://huggingface.co/BAAI/bge-reranker-v2-m3) и [документацию FlagEmbedding](https://github.com/FlagOpen/FlagEmbedding/blob/master/examples/inference/reranker/README.md).

Подробная запись попыток: [reranker feasibility run](runs/reranker-feasibility-20261125T171000Z.json).

## Решение

Не добавлять reranker в runtime до возможности повторить benchmark на той же heldout выборке. Для следующего прогона нужны доступные PostgreSQL/Qdrant, локальный кэш закреплённых BGE‑M3 weights и кэш reranker либо доступ к Hugging Face. Затем сравнить RRF с cross-encoder rerank на 20–30 уже разрешённых кандидатов, включая время CPU, p50/p95, MRR@10, Recall@10 и категориальные изменения. До положительного результата production path остаётся прежним RRF.
