# Производительность эмбеддингов

Дата: 2026-11-27

Статус: 31.1 готов; encoder-only CPU baseline и повторные профили Torch threads
и внутреннего inference batch выполнены. Они показывают кандидатов для следующего
quality gate, но не подтверждают production-настройку. Heldout quality check и API
load acceptance ожидают доступный PostgreSQL/Qdrant стенд. Повторный preflight
2026-11-27 подтвердил, что Docker Engine и порты PostgreSQL/Qdrant недоступны;
[отчёт](runs/retrieval-quality-preflight-20261127.json). Production конфигурация
не менялась.

## Цель и разбиение работы

Шаг 31 выполняется до выбора оптимизации. Менять модель, точность, CPU/GPU,
кэширование или место запуска без сопоставимого baseline нельзя.

1. **31.1 — протокол и preflight:** зафиксировать модель/ревизию, hardware,
   параметры Torch, холодное первое encode, разогретые batch sizes, конкурентные
   вызовы и безопасный формат отчёта. Готово: есть повторяемый harness,
   зафиксирована среда, прогон создаёт запись даже при недоступных весах.
2. **31.2 — baseline текущего CPU адаптера:** запустить повторяемый synthetic
   throughput/latency/RSS профиль с локальными weights; отдельно пройти heldout
   retrieval regression и записать оба результата в `research/`.
3. **31.3 — кандидаты оптимизации:** после baseline менять по одному фактору:
   число Torch threads, batch size модели, ограниченное кэширование query
   embeddings, отдельный сервис, ONNX/квантизацию и GPU только при доступности.
   Для каждого кандидата учитывать cold start, устойчивый throughput, p50/p95,
   CPU, RAM и стоимость эксплуатации.
4. **31.4 — выбор и rollout:** оставить текущий путь, если выигрыш не доказан;
   иначе включать только вариант, который сохраняет retrieval качество и ACL,
   документирует индексную совместимость и воспроизводится на heldout наборе.
5. **31.5 — API нагрузка:** отдельно проверить сквозные HTTP запросы k6/Locust после
   baseline адаптера; фиксировать целевую конкурентность, ошибки, p95, очередь и
   ресурсы, не смешивая время LLM с inference эмбеддингов.

## Измерительный контракт

`scripts/benchmark_embeddings.py` использует текущий `BgeM3Encoder`, закреплённую
ревизию BGE-M3 и только короткие русские синтетические строки. Скрипт запрещает
сетевую загрузку: сначала ищет полный snapshot в локальном кэше Hugging Face.
В отчёт не попадают тексты запросов/документов и значения переменных окружения.

Измеряются холодный первый вызов (включая lazy load модели), затем прогретые
вызовы с разными размерами входного batch и уровнями конкурентности. Сохраняются
cold load и per-profile RSS до/после/пик, p50/p95 задержки вызова и элемента,
items/second, process CPU time и эквивалент занятых CPU-ядер. CPU thread count
задаётся для всего отдельного процесса; каждый вариант thread count нужно
запускать заново. `--batch-sizes` задаёт размер запроса к адаптеру,
`--inference-batch-size` — внутренний batch FlagEmbedding. В приложении значение
по умолчанию остаётся `8`; tuning параметр задаёт только в изолированном профиле.

Команда после подготовки локального кэша:

```powershell
uv run --locked --extra retrieval --extra benchmark python scripts/benchmark_embeddings.py `
  --calls 20 --batch-sizes 1 4 8 16 --concurrency 1 2 4 8 `
  --torch-threads 4 --inference-batch-size 8
```

`--calls` задаёт фиксированное число запросов для каждого профиля; оно не
умножается на concurrency, чтобы сравнение уровней конкурентности не меняло
общее число операций.

Для сравнения CPU thread counts запустить процесс отдельно с `--torch-threads 1`,
`2`, `4` и `8`. По умолчанию отчёт автоматически создаётся в
`research/retrieval/runs/embedding-performance-<UTC>.json`.

Критерии для оптимизации: повторяемое улучшение p95 или throughput на целевой
конкурентности; нет ухудшения heldout Recall@5/10 и MRR@10 сверх шума малого
набора; запрещённые источники остаются недоступными (leak rate = 0). Качество и
производительность сохраняются отдельными измерениями.

## Исторические точки сравнения

Предварительный разбор совместимости альтернатив записан в
[embedding runtime options](embedding-runtime-options-20261127.md).

Последний сохранённый heldout retrieval baseline содержит 100 запросов: первый
encode занял 14,592.68 ms, оставшиеся batch encode — 12,633.12 ms; RRF MRR@10 —
0.5383, p95 поиска — 408.65 ms. В JSON нет сведений о CPU, RAM, Torch thread
count и пиковом RSS, поэтому результат остаётся историческим ориентиром, а не
сопоставимым текущим performance baseline.

Показательная демо-сборка ранее использовала CPU с четырьмя Torch threads и
прогретую модель; гибридный API поиск на корпусе из 18 фрагментов имел p95
1.16–1.85 s в двух небольших сериях. Эти значения включают retrieval и запрос
к Qdrant, а не только encode, и не объединяются с encoder-only метриками.

## Preflight и подготовка весов 2026-11-27

Текущий стенд: Windows 11, Python 3.12.7, 8 физических / 16 логических CPU,
15.34 GiB RAM, Torch `2.15.0+cpu`, без CUDA. Snapshot
`BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181` первоначально не был в
локальном cache; offline-проверка это зафиксировала. Затем публичный snapshot был
скачан в локальный Hugging Face cache, вне репозитория: суммарный размер пяти
обязательных файлов — 2,278,319,758 bytes. Запись этого действия:
[model cache run](runs/embedding-model-cache-20261127.json). Краткий первый
benchmark был остановлен до завершения, и его частичные значения отброшены:
[interrupted run](runs/embedding-profile-interrupted-20261127.json).

Первый offline preflight до загрузки: [missing weights report](runs/embedding-performance-20261127T054031Z.json).

## Encoder-only CPU baseline

Запуск: 20 вызовов на каждую конфигурацию, query batches 1/4/8/16, concurrency
1/2/4/8, Torch threads 4. Полный JSON:
[BGE-M3 encoder baseline](runs/embedding-performance-20261127T060606Z.json).

| Конфигурация | p50 на вызов | p95 на вызов | Входов/с | Комментарий |
| --- | ---: | ---: | ---: | --- |
| Холодный первый encode | 16.27 с | — | — | Первый load + один synthetic query; RSS вырос примерно с 208 MiB до 1.84 GiB. |
| Query batch 1 | 0.64 с | 0.66 с | 1.58 | 20 вызовов. |
| Query batch 4 | 1.62 с | 3.19 с | 2.02 | Лучший throughput в этой серии, но больше latency на вызов. |
| Query batch 8 | 6.38 с | 7.11 с | 1.25 | FlagEmbedding внутренний batch 8. |
| Query batch 16 | 8.97 с | 10.18 с | 1.74 | Внутри два inference batches; высокий latency для одного вызова. |

Вызовы были прогретыми. Профили шли последовательно в фиксированном порядке, а
система показала колебание CPU latency между сериями; это начальная точка, не
финальный tuning verdict. Для p95 использовалось только 20 наблюдений, поэтому
это примерно максимальный образец серии, а не точная оценка хвоста.

| Параллельные запросы к одному encoder | p50 одного request с ожиданием lock | p95 | Всего запросов/с |
| ---: | ---: | ---: | ---: |
| 1 | 1.27 с | 1.34 с | 0.79 |
| 2 | 2.54 с | 2.62 с | 0.79 |
| 4 | 5.07 с | 5.20 с | 0.78 |
| 8 | 10.19 с | 10.30 с | 0.78 |

Эта форма согласуется с явной блокировкой в `BgeM3Encoder`: конкурентные
вычисления сериализуются и throughput не растёт. Для устранения нужно отдельно
рассмотреть batching queue/worker, а не просто убрать lock — безопасность
параллельного вызова модели надо доказать. Пик RSS в процессе серии — около
1.97 GiB; GPU не был доступен.

## Повторное сравнение кандидатов — 2026-11-27

Чтобы проверить предварительные результаты на большей выборке, каждый процесс
ниже выполнил 20 измеряемых вызовов после двух исключённых warmup calls. Torch
thread сравнивался на одном synthetic query за вызов; inference batch — на
внешнем запросе из 8 строк. В каждом профиле concurrency равна 1. Профили
запускались последовательно в порядке, указанном временем в именах JSON; это
небольшой локальный эксперимент, а не контроль температуры/частоты CPU.

| Сравнение | Настройка | p50 вызова | p95 вызова | Элементов/с | CPU cores | Cold encode |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Torch threads, batch 1 | 4 | 706 ms | 747 ms | 1.42 | 3.93 | 33.67 s |
| Torch threads, batch 1 | 8 | 626 ms | 668 ms | 1.57 | 7.86 | 14.54 s |
| Internal inference batch, 8 внешних строк | 8 | 3.32 s | 3.43 s | 2.40 | 3.91 | 15.00 s |
| Internal inference batch, 8 внешних строк | 4 | 2.42 s | 2.71 s | 3.27 | 3.94 | 16.15 s |

В этой серии 8 Torch threads улучшили прогретый single-query throughput примерно
на 11% относительно 4 threads, одновременно почти удвоив занятость CPU-ядер.
Internal batch 4 показал примерно на 36% больше throughput, чем 8, при меньшей
latency на вызов; число входов одинаково (160 в каждой серии). Отдельный короткий
эксперимент ранее показал меньший выигрыш, поэтому размер эффекта пока нестабилен.
Cold-start для 4-thread профиля заметно выбивается и подчёркивает вариативность
среды. Эти результаты дают направление для проверки на реальной retrieval
нагрузке, но сами по себе не оправдывают изменения приложения: нет оценки
Recall/MRR, ACL и профиля при целевой конкурентности.

Raw run reports:
[threads 4](runs/embedding-performance-20261127T075152Z.json),
[threads 8](runs/embedding-performance-20261127T075305Z.json),
[internal batch 8](runs/embedding-performance-20261127T075354Z.json),
[internal batch 4](runs/embedding-performance-20261127T075538Z.json).

## Короткая Torch threads разведка

Чтобы понять направление для tuning, выполнены короткие изолированные прогоны
`calls=4`, batches 1/4 и concurrency 1/4:

| Torch threads | Cold first encode | Single query p50 | Throughput at concurrency 1 | Single query p50 at concurrency 4 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 34.52 с | 2.57 с | 0.38 requests/с | 5.14 с |
| 2 | 33.10 с | 2.01 с | 0.48 requests/с | 4.12 с |
| 4 | 16.27 с | 1.27 с* | 0.79 requests/с* | 5.07 с* |
| 8 | 31.10 с | 0.93 с | 1.08 requests/с | 1.86 с |

`*` — полная серия 20 calls с отдельным JSON; малые thread-прогоны имеют всего
четыре вызова на профиль и выполнены позже, поэтому машинный нагрев/текущая
нагрузка могли повлиять на результаты. Их JSON: [1 thread](runs/embedding-performance-20261127T061753Z.json),
[2 threads](runs/embedding-performance-20261127T061946Z.json),
[8 threads](runs/embedding-performance-20261127T062121Z.json). Восемь threads —
кандидат на повтор, не принятое production значение: cold load у него медленнее,
а качество и более длинные серии ещё не проверены.

## Internal inference batch разведка

Для сравнения добавлен constructor-only `inference_batch_size` в `BgeM3Encoder`;
значение приложения по умолчанию осталось 8. Измерялось в отдельных процессах:
внешний query batch 8, Torch threads 8, три вызова на профиль.

| Внутренний batch | Входов/с | p50 на 8-item вызов | Peak RSS |
| ---: | ---: | ---: | ---: |
| 1 | 1.97 | 4.06 с | 1.84 GiB |
| 4 | 2.84 | 2.82 с | 1.86 GiB |
| 8 | 2.48 | 3.21 с | 1.87 GiB |
| 16 | 2.46 | 3.29 с | 1.87 GiB |

Затем batch 4 и 8 повторены по 10 вызовов: batch 4 — **2.67 inputs/s**, p50
**3.00 s**, p95 **3.26 s**; batch 8 — **2.46 inputs/s**, p50 **3.26 s**, p95
**3.35 s**. Эти короткие синтетические серии дают batch 4 небольшое преимущество
и почти одинаковый RSS. Отчёты: [batch 1](runs/embedding-performance-20261127T062909Z.json),
[batch 4, initial](runs/embedding-performance-20261127T063011Z.json),
[batch 8, initial](runs/embedding-performance-20261127T063110Z.json),
[batch 16](runs/embedding-performance-20261127T063211Z.json),
[batch 4, repeat](runs/embedding-performance-20261127T063346Z.json),
[batch 8, repeat](runs/embedding-performance-20261127T063514Z.json).

Batch 4 — кандидат для следующей quality-backed проверки, не принятое изменение.
Batching на внешнем API уровне, latency отдельных запросов и результаты на
heldout корпусе требуют отдельной проверки.

## Оставшиеся проверки

1. Повторить heldout retrieval regression с зафиксированной BGE-M3 моделью и
   сравнить Recall@5/10, MRR@10, latency и ACL leak rate.
2. Для этого нужны PostgreSQL и Qdrant. Docker Desktop был запущен, но Docker
   Engine pipe не появился; loopback ports 5432 и 6333 также не слушали. API/DB/Qdrant
   acceptance не выполнялся.
3. Повторить thread count в новом прогоне с большим числом образцов и сменить
   порядок профилей. Внутренний FlagEmbedding batch 1/4/8/16 уже измерен
   предварительно; результаты приведены ниже, batch 4 надо повторить на большем
   числе вызовов после quality gate.
4. Только после quality check решать, нужны ли dynamic batching, query cache,
   отдельный сервис или альтернативный runtime.

До этих проверок PyTorch/BGE-M3 production путь остаётся без изменений.
