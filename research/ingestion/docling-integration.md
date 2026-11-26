# Исследование импорта DOCX/PDF через Docling

Дата: 2026-11-26

Назначение: зафиксировать технические решения для шага 15 MVP-плана.

Статус: parser и PostgreSQL import smoke на synthetic DOCX/PDF выполнен 2026-11-26. Web image собран и проверен по HTTP через Compose; интерактивный браузерный smoke не выполнен из-за ограничения Windows browser automation.

## Проверенные возможности

- Текущая официальная документация Docling описывает `DocumentConverter` для локальных PDF и DOCX, page-aware экспорт Markdown и лимиты размера/страниц: [supported formats](https://docling-project.github.io/docling/usage/supported_formats/), [DocumentConverter API](https://docling-project.github.io/docling/reference/document_converter/), [DoclingDocument API](https://docling-project.github.io/docling/reference/docling_document/).
- OCR для сканированных PDF включается через `PdfPipelineOptions.do_ocr`; PDF processing timeout выдаёт `PARTIAL_SUCCESS`, а не обязательно исключение. Импорт поэтому должен отклонять любой результат со статусом, отличным от полного `SUCCESS`: [pipeline options](https://docling-project.github.io/docling/reference/pipeline_options/), [OCR](https://docling-project.github.io/docling/concepts/OCR/).
- Параметры `max_num_pages` и `max_file_size` принимаются непосредственно `DocumentConverter.convert`: [advanced options](https://docling-project.github.io/docling/usage/advanced_options/).

## Принятые решения

- Docling устанавливается отдельно от runtime API: optional extra `document-parsing` использует `docling[rapidocr]>=2.152,<3`; в lockfile разрешён Docling **2.153.0** и `onnxruntime` **1.32.0**. Без extra `rapidocr` OCR adapter не запускается.
- Разрешены только DOCX и PDF; PDF pipeline включает full-page OCR на кириллице, извлечение таблиц и timeout 120 секунд. Full-page режим нужен для сканов без текстового слоя, у которых layout pipeline может не выделить область текста. Word pipeline также получает общий Docling `document_timeout`.
- Жёсткие лимиты текущего adapter-а: 25 MiB на источник и 200 страниц. Неполная конвертация и пустой результат блокируют публикацию версии.
- Страницы сериализуются в Markdown и превращаются в chunks с существующим `chunks.page`; схема БД менять не потребовалось. Векторы получают стабильные UUID для page parent и child chunks.
- Markdown использует старые `## номер. Заголовок` правила, 1 MB лимит и newline-normalized fingerprint. DOCX/PDF получают fingerprint SHA-256 исходных байтов; защищённая выдача оригинала перепроверяет fingerprint и размер файла.
- OCR-извлечённый текст считается кандидатом для поиска, но система не заявляет точность OCR без отдельного измерения.
- Текущий signatory manifest ссылается на доказательства по `section`, поэтому page-only PDF citations пока нельзя использовать в `EvidenceSpec` правил подписания. Перед извлечением правил из PDF на шаге 17 контракт evidence нужно расширить до locator union (section/page) и проверить его end-to-end.

## Проверки и ограничения

- Ruff lint/format, `uv lock --check --offline` и `git diff --check` прошли.
- `uv sync --locked --extra document-parsing --extra retrieval` установил зависимости для этого прогона. Docling загрузил layout/табличные модели, а RapidOCR — детектор, классификатор, русскую модель распознавания и ONNX Runtime. Сетевые модели являются runtime-предпосылкой первого импорта.
- Подготовлен воспроизводимый синтетический corpus в `fixtures/ingestion/`: DOCX с русским текстом и таблицей, PDF с текстовым слоем, image-only PDF с русским сканом `ПРИКАЗ 7`; генератор — `scripts/build_ingestion_fixtures.py`. Эти данные не содержат реальных документов и не являются benchmark-ом качества.
- Целевые unit-тесты `tests/ingestion/test_docling_parser.py` прошли после изменений: 6 passed. Они проверяют структуру fixtures, сортировку/пустые страницы, лимиты, partial status и page locators/fingerprints manifest-подготовки на fake converter. Ruff lint/format, offline lockfile check и `git diff --check` также прошли.
- Реальный запуск Docling выполнен на трёх fixtures: DOCX дал русский текст и таблицу `Роль / Срок`; searchable PDF дал `SYNTHETIC POLICY - PAGE ONE`; image-only scan прошёл full-page OCR и дал `ПРИКАЗ 7` (в Markdown Docling добавил заголовок `##`). `prepare_manifest` сформировал три документа с page locator `1`; итог записан в [run report](runs/docling-fixtures-20261126T080100Z.json). Это интеграционный smoke, не оценка качества на реальных документах.
- В ходе прогона исходный пиксельный псевдошрифт scan fixture не распознавался. Генератор изменён на системный шрифт с кириллицей, чтобы формировать естественный читаемый текст. Результат OCR подтвердил, что выбранный fixture проходит путь end-to-end.
- PostgreSQL publication выполнена два раза на той же базе с миграцией `0010`; оба запуска создали по 3 документа, 3 версии и 3 page citations с одинаковыми UUID. Прямая проверка подтвердила в базе ровно 3 соответствующих документа/версии и по одному chunk на странице 1. Web image собран и запущен через Compose: корень и проксированный `/health/live` вернули `200`, `/api/v1/metadata-candidates` без сессии ожидаемо вернул `401`. Полноценный интерактивный browser UI smoke остался непроверенным из-за ограничения URL policy Windows browser automation. OCR recall на целевых документах также следует измерить отдельно.
- Page-by-page Markdown сохраняет страницу как citation locator, но качество порядка чтения колонок, сложных таблиц, сносок и OCR зависит от input layout и требует проверки на целевых примерах.
