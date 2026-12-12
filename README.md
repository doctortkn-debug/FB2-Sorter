# FB2 Sorter

Local desktop tool for organizing, repairing, optimizing and exporting large FB2 ebook collections. Originally developed for Flibusta and LibRusEc library archives.

**Current version: 4.1 RC3 — release candidate, not stable.** Version 3.5.1 was used on a large real collection; a complete real-library run of 4.1 has not yet been validated.

## Features

- ZIP/INPX analysis, genre and language filters, filesystem library creation.
- FB2 repair, image optimization, duplicate detection and bibliographic normalization.
- FB2 and individual FB2.ZIP output; limited EPUB/PDF support and experimental conversion.
- SQLite project state, resume/update, SHA-256 verification, compact diagnostics.
- Built-in reader, search and selective export; Russian and English interface (partial dynamic-message translation).

## Getting started

On Windows, install 64-bit Python 3.11 or 3.12 with Tcl/Tk, extract the package and run `Start_FB2_Sorter.bat`. Dependencies install into a separate virtual environment. Start with a small independent project and Analysis only; never use the only copy of a library for testing.

Manuals: [English](README_ENG.pdf) · [Русский](README_RUS.pdf) · [Quick start](QUICK_START_ENG.txt) · [Быстрый старт](QUICK_START_RUS.txt).

## Validation and scope

RC3 fixes two Windows CI test issues (UTF-8 reading and synthetic restore fixtures), adds an explicit same-drive rejection test, and preserves production restore safety. See [RC3 test results](TEST_RESULTS_RC3.txt). Windows RC3 CI remains pending. / RC3 исправляет два сбоя тестов Windows, не ослабляя защиту восстановления.

RC2: 207 distinct passing tests in 40 isolated modules under Linux/Python 3.13/Xvfb. A combined run encountered a Tkinter cleanup error. Native Windows/exFAT and a full real-library transfer remain unverified. See [test results](TEST_RESULTS_RC2.txt).

No ebooks, source archives or user databases are distributed. Use only material you are entitled to process. The bundled genre statistics and bibliographic rules are reference data; provenance and redistribution review is pending. No new license has been assigned pending review.

## Русский

FB2 Sorter — локальное приложение для создания независимой файловой библиотеки. Изначально разработано для архивов Флибусты и Либрусека. Поддерживает анализ ZIP/INPX, фильтры, восстановление FB2, оптимизацию изображений, поиск дублей, продолжение проекта, проверку SHA-256, чтение и выборочный экспорт.

Текущая версия — **4.1 RC3**, релиз-кандидат. Полный перенос реальной библиотеки в 4.1, Windows/exFAT и работа с сотнями тысяч файлов ещё требуют проверки. Не используйте единственную копию готовой библиотеки для испытаний.

[Руководство](README_RUS.pdf) · [Быстрый старт](QUICK_START_RUS.txt) · [Изменения RC3](RELEASE_RUS.txt). Книги и пользовательские базы не распространяются. Лицензия пока не назначена.
