# Исследование импорта DOCX/PDF через Docling

Дата: 2026-11-26

Назначение: зафиксировать технические решения для шага 15 MVP-плана.

Статус: реализация добавлена; проверка качества распознавания на файлах ещё не проведена.

## Проверенные возможности

- Текущая официальная документация Docling описывает `DocumentConverter` для локальных PDF и DOCX, page-aware экспорт Markdown и лимиты размера/страниц: [supported formats](https://docling-project.github.io/docling/usage/supported_formats/), [DocumentConverter API](https://docling-project.github.io/docling/reference/document_converter/), [DoclingDocument API](https://docling-project.github.io/docling/reference/docling_document/).
- OCR для сканированных PDF включается через `PdfPipelineOptions.do_ocr`; PDF processing timeout выдаёт `PARTIAL_SUCCESS`, а не обязательно исключение. Импорт поэтому должен отклонять любой результат со статусом, отличным от полного `SUCCESS`: [pipeline options](https://docling-project.github.io/docling/reference/pipeline_options/), [OCR](https://docling-project.github.io/docling/concepts/OCR/).
- Параметры `max_num_pages` и `max_file_size` принимаются непосредственно `DocumentConverter.convert`: [advanced options](https://docling-project.github.io/docling/usage/advanced_options/).

## Принятые решения

- Docling устанавливается отдельно от runtime API: optional extra `document-parsing`; в lockfile разрешён Docling **2.153.0** в диапазоне `>=2.152,<3`.
- Разрешены только DOCX и PDF; PDF pipeline включает OCR на русском (`iso:ru`), извлечение таблиц и timeout 120 секунд. Язык задан явно, чтобы OCR не использовал неподходящий default. Word pipeline также получает общий Docling `document_timeout`.
- Жёсткие лимиты текущего adapter-а: 25 MiB на источник и 200 страниц. Неполная конвертация и пустой результат блокируют публикацию версии.
- Страницы сериализуются в Markdown и превращаются в chunks с существующим `chunks.page`; схема БД менять не потребовалось. Векторы получают стабильные UUID для page parent и child chunks.
- Markdown использует старые `## номер. Заголовок` правила, 1 MB лимит и newline-normalized fingerprint. DOCX/PDF получают fingerprint SHA-256 исходных байтов; защищённая выдача оригинала перепроверяет fingerprint и размер файла.
- OCR-извлечённый текст считается кандидатом для поиска, но система не заявляет точность OCR без отдельного измерения.
- Текущий signatory manifest ссылается на доказательства по `section`, поэтому page-only PDF citations пока нельзя использовать в `EvidenceSpec` правил подписания. Перед извлечением правил из PDF на шаге 17 контракт evidence нужно расширить до locator union (section/page) и проверить его end-to-end.

## Проверки и ограничения

- Ruff lint/format, `uv lock --check --offline` и `git diff --check` прошли.
- Тесты и реальные конвертации здесь не запускались. Docling не установлен в локальном runtime; загрузка его OCR/layout моделей не выполнялась.
- Подготовлен воспроизводимый синтетический corpus в `fixtures/ingestion/`: DOCX с русским текстом и таблицей, PDF с текстовым слоем, image-only PDF с русским сканом `ПРИКАЗ 7`; генератор — `scripts/build_ingestion_fixtures.py`. Эти данные не содержат реальных документов и не являются benchmark-ом качества.
- Целевые unit-тесты `tests/ingestion/test_docling_parser.py` прошли: 6 passed. Они проверяют структуру fixtures, сортировку/пустые страницы, лимиты, partial status и page locators/fingerprints manifest-подготовки на fake converter. Ruff lint/format, offline lockfile check и `git diff --check` также прошли до добавления fixtures.
- Реальный запуск Docling и OCR на этих fixtures пока не выполнен: optional dependency и OCR/layout модели в локальном runtime не установлены. Поэтому генерация OCR текста `ПРИКАЗ 7`, извлечение таблиц самим Docling и качество OCR всё ещё требуют интеграционного smoke-run после установки `document-parsing` и загрузки моделей. Затем отдельно оценить OCR recall и разметку таблиц на целевых примерах.
- Page-by-page Markdown сохраняет страницу как citation locator, но качество порядка чтения колонок, сложных таблиц, сносок и OCR зависит от input layout и требует проверки на целевых примерах.
