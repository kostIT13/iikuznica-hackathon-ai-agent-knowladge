# Возможности альтернативного embedding runtime

Дата: 2026-11-27

Статус: предварительная совместимость изучена; production benchmark не выполнялся.

## Короткий вывод

FastEmbed не выглядит drop-in заменой текущему `BGE-M3 + FlagEmbedding`: в
официальном перечне FastEmbed нет `BAAI/bge-m3`. FastEmbed поддерживает отдельные
dense и sparse модели, включая multilingual dense варианты, но это другой
retrieval pipeline и требует отдельного eval и переиндексации. До замены сначала
нужно получить сопоставимый baseline текущего закреплённого encoder.

## Совместимость с текущим retrieval контрактом

Текущий `BgeM3Encoder` за один запуск выдаёт BGE-M3 dense vector (1024 элемента)
и lexical sparse weights. Именно их `DocumentSearch` передаёт Qdrant для dense,
sparse и RRF поиска. BGE-M3 также умеет ColBERT, но проект этот канал сейчас не
индексирует. [Карточка BGE-M3](https://huggingface.co/BAAI/bge-m3) описывает
мультиязычную поддержку, 1024 dense размерность и одновременные dense, sparse и
multi-vector возможности.

В перечне [поддерживаемых FastEmbed моделей](https://qdrant.tech/documentation/embeddings/fastembed/)
есть `intfloat/multilingual-e5-large` для multilingual dense-векторов и отдельные
sparse модели `Qdrant/bm25`, `Qdrant/bm42-all-minilm-l6-v2-attentions`, miniCOIL
и SPLADE. `BAAI/bge-m3` там нет. FastEmbed использует ONNX Runtime и документирует
независимые dense/sparse/multivector model families; это позволяет собрать
альтернативный pipeline, но не сохраняет текущий выход sparse head и модельные
совместимости автоматически. [FastEmbed overview](https://qdrant.tech/documentation/fastembed/)

Следствия возможной замены:

- dense и sparse для загруженных документов и запросов должны быть построены той
  же парой моделей и теми же параметрами;
- sparse vocabulary/weight semantics модели-замены будут другими, поэтому старые
  BGE-M3 sparse vectors нельзя смешивать с новыми; потребуется полная переиндексация;
- если dense модель или размерность меняется, collection/vector configuration и
  версия индекса тоже должны обновиться;
- русский язык и точность на регламентах проверяются внутренним heldout golden set;
- ACL и фильтрация остаются прикладными гарантиями и не могут ослабляться при
  смене encoder или разделении dense/sparse сервисов.

Официальный upstream BGE-M3 приводит пример `BGEM3FlagModel`, с отдельными
параметрами `batch_size` и `max_length`, а для dense, sparse и ColBERT показывает
специализированные outputs. Это делает настройку текущего runtime и batch
профиля более прямым первым экспериментом, чем custom ONNX export.
[FlagEmbedding BGE-M3 usage](https://github.com/FlagOpen/FlagEmbedding/blob/master/research/BGE_M3/README.md)

## Кандидаты для последовательной проверки

| Вариант | Ожидаемая польза | Что потребуется доказать | Решение сейчас |
| --- | --- | --- | --- |
| Torch threads и внутренний batch size BGE-M3 | Меньше CPU contention или выше throughput без замены модели | Fresh-process latency/throughput/RSS, heldout retrieval без регрессии | Первый кандидат после baseline |
| FastEmbed dense + отдельная sparse модель | Меньше зависимостей inference и возможное ускорение CPU | Русский heldout качество, RRF, переиндексация, память двух моделей | Не drop-in; оставить последующим экспериментом |
| ONNX для BGE-M3 | Возможно убрать PyTorch runtime, оставить исходную модель | Эквивалентность dense и sparse heads, support длин последовательностей, качество и качество конвертации | Не предполагать поддержку без отдельного прототипа |
| GPU inference | Выше throughput при наличии совместимого GPU | Устройство, VRAM, стоимость и поведение на целевом deployment | Нет CUDA на текущем benchmark host |
| Отдельный embedding service | Независимо масштабировать inference от FastAPI | Сетевая задержка, очередь, deployment/health и отказоустойчивость | Только если локальный API профиль покажет bottleneck |
| Bounded query embedding cache | Снизить повторную стоимость часто задаваемых запросов | Реальный hit rate, TTL/size bounds, tenant/privacy handling, invalidation/versioning | Только после измерения повторов; cache misses не должны менять ответ |

## Решение для шага 31

1. Не менять зависимости и production encoder в рамках этого исследования.
2. Сначала завершить 31.2 на доступном snapshot BGE-M3: synthetic encoder
   profiles и независимый heldout retrieval regression.
3. Затем отдельно сравнить Torch threads и внутренние batch sizes; сравнивать
   thread counts свежими процессами.
4. FastEmbed рассматривать только как вторую модельную конфигурацию с новой
   hybrid парой dense+sparse и полным rebuild тестового индекса.
5. Любой вариант принимается по retrieval метрикам и нулевой утечке запрещённых
   источников, а не только по миллисекундам encode.

## Источники

- [Qdrant FastEmbed supported model registry](https://qdrant.tech/documentation/embeddings/fastembed/)
- [Qdrant FastEmbed architecture and ONNX Runtime](https://qdrant.tech/documentation/fastembed/)
- [BAAI BGE-M3 model card](https://huggingface.co/BAAI/bge-m3)
- [FlagEmbedding BGE-M3 examples](https://github.com/FlagOpen/FlagEmbedding/blob/master/research/BGE_M3/README.md)
