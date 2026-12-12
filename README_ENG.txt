FB2 Sorter v4.1 RC3

RC3: fixed UTF-8 decoding in regression tests and the snapshot restoration test fixture; added a separate test of the Windows same-drive rejection. Production restore logic, schema 4.1.0 and error-review version are unchanged. RC2 CI: Linux 40/40, Windows 38/40; Windows RC3 CI and real two-volume restoration remain unverified. See TEST_RESULTS_RC3.txt.

1. Purpose and scope

FB2 Sorter is a local application for creating an independent filesystem library. It was designed for Flibusta and Librusec archives. Compatibility with other real-world book archives has not been tested.

Primary formats: ZIP archives containing FB2, standalone FB2 and individual FB2.ZIP. EPUB and PDF are secondary formats with limited support; cross-format conversion is experimental.

The resulting library is accessible in a normal file browser without the application or registration. The application does not download books. Keep source archives separately.

RC3 status (release candidate, not stable): a complete Flibusta/Librusec transfer with v4.1, operation on Windows/exFAT and hundreds of thousands of files have not been validated. Tests were mainly run on small synthetic collections under Linux.

2. Installation and interface

Extract the ZIP into a separate folder. Do not overwrite an earlier installation. Install 64-bit Python with Tcl/Tk; 3.11 or 3.12 is recommended. Run Start_FB2_Sorter.bat.

Install_Dependencies.bat installs dependencies separately into .venv. Internet may be required to install packages. Use preflight428.py for diagnostics. A clean Windows installation has not yet been tested.

Three tabs: Processing for configuration, execution, monitoring and reports; Library for browsing, reading, export and verification. Transfer selected books for INPX search and selective export. RUS/ENG changes presentation, not genre codes or filenames. Translation of dynamic messages is partial.

Windows settings are stored in %LOCALAPPDATA%\FB2 Sorter v4.1-preview. Keep project databases separate from source and destination, preferably on an SSD. Never write to a project from two applications.

3. Creating a new library

1. Verify the downloaded distribution in your torrent client. Select the folder containing ZIP archives and the current INPX if available. INPX is an index, not book content. Keep backup and diagnostic ZIP files outside the source.

2. Under Reports / project, create a new independent project if another project was previously used. Choose a separate empty folder, not the drive root: even apparently empty drives may contain hidden system files. Source, destination and working database must be separate.

3. Choose output format, filters, reserve, image and performance profiles. Run Analysis only. Review errors, plan, allocated-space estimate and book count. A hypothetical plan does not by itself authorize writing.

4. Run Create library. If space is insufficient, a conflict occurs or the volume changes, investigate the blocking reason. Do not delete unrelated files to bypass safeguards.

5. Wait for verification; inspect verification.json and verification.csv. Save a consistent SQLite backup on another drive.

4. Formats, filters and quality

FB2 is stored as individual files. FB2.ZIP contains one FB2 per ZIP; source FB2 is unpacked and compressed anew. Levels: 1, 6, 9. ZIP planning accounts for actual compression; image optimization is disabled for ZIP output. Format and level are fixed for an already written project.

On a clean installation, genre and language exclusions are disabled. A checked genre means exclusion, not inclusion. Previous preset restores the old standard selection; custom profiles can be saved and explicitly applied.

In FB2 mode, Original avoids image downscaling. Auto permits optimization when space is insufficient; High and Compact constrain or extend allowed transformations. Review the plan before writing. ZIP compression does not preclude repair of damaged source XML.

Deduplication considers content, metadata and images. It aims to retain different translations and editions, but cannot guarantee bibliographic completeness or absence of censorship. Path normalization does not rewrite metadata merely to match folder names.

5. Updating and resuming

Before updating, finish the previous process, make an application backup and verify the updated distribution. Do not modify archives during processing. Retain replaced originals outside the source folder.

Import the old project under Reports / project: SQLite, ZIP/7z or the previous project folder. An external utility may be required for 7z. Select the existing library folder and correct volume; do not delete anything; explicitly select the imported-project filters profile (Фильтры импортированного проекта); current filters are not switched automatically. Check format, size limits and image profile. RC3 schema version is 4.1.0; v3.5.1 used 3.5.0. The v4.1-preview settings directory is retained for compatibility.

Start with Analysis only: it does not write books but updates the database and reports. An update checks registered files, not just failed sources. Then use Update library. Unchanged exported books are retained; historical versions and disappeared works are not automatically deleted. Changing the format of an existing project is blocked.

To stop, use Stop and wait for reports. After restarting, select the old database and Resume project. Do not manually delete intent.json, state.sqlite3 or WAL/SHM files. Recovery may require checking files again.

Recalculate plan uses saved data; new archives or INPX require analysis. Verify library checks actual state against registered files.

Error review and deferred books (RC3)

Separate error-review version. Remaining old failed FB2s are retried once on the next source analysis if not already reviewed by algorithm 4.1-rc2-error1, retained in RC3. The language-review version is unchanged; successful books are not re-read solely due to the error-review version. Ordinary source/filter changes still apply.

Deterministic FB2 preparation failures or FB2/ZIP plan-size mismatches for unexported books are deferred as retry; other writes continue. The deferred book remains pending in verification and is reanalyzed on the next run. Source SHA-256 mismatches, changes to sources, mismatches for previously exported files, insufficient space, destination changes, file conflicts and unknown failures remain blocking.

6. Performance and safety

The automatic profile considers CPU and RAM. Manual bounds: 1–61 workers, buffer 32–32768 MiB. This is a queue limit, not a guarantee of total RAM use. Avoid excessive buffers on low-memory PCs.

Default reserve is 5 GB. The default hypothetical cluster is 4096 bytes; actual writing uses the destination volume. Logical file size and allocated space differ.

SQLite commits per book are the conservative mode. Batches of 16/64 are experimental. Do not open an unfinished batch in an earlier version. Per-file verification remains enabled.

Anti-cat mode is enabled manually; unlock by holding the confirmation button for three seconds. This prevents accidental input, not a substitute for technical safeguards. Do not disconnect a drive during writing.

The disk benchmark uses a temporary 64 MiB file outside the library. The book benchmark accepts up to 32 individual FB2/FB2.ZIP files. SMART requires smartmontools and manual device identification. Results do not guarantee actual full-write throughput.

7. Browsing, reading and export

In the Library tab, open the destination or another folder. Browsing and filename search do not require source archives. Registered-catalog search needs the working database; results are limited to 500.

FB2 and FB2.ZIP: the built-in reader supports contents, search, illustrations, styles, notes/links, bookmarks, annotations, highlights, profiles, themes and fullscreen. Unpacked FB2 limit: 64 MiB. Tables are viewed separately; complex layout is limited.

EPUB uses a text view without full CSS or image support. PDF displays pages through PDFium and supports text-layer search and contents when available. OCR and full continuous scrolling are not implemented. Very large PDFs have not been tested.

External export: select books, folders or the whole library, destination, structure and format mappings. By default retain the tree and source format. Review the plan. Identical files need not be copied again; conflicting files are not replaced.

FB2 ↔ FB2.ZIP preserves unpacked FB2 bytes. Cross-format conversion to/from EPUB/PDF is experimental and mainly text-based; images, formatting and metadata may be lost. Do not delete originals.

8. Maintenance and reports

Full SHA-256 + FB2 verification reads registered books and checks hashes, FB2 structure and missing files. Source ZIP archives are not needed; the matching database is required. Verification does not automatically repair or delete books.

A project snapshot in _FB2_Sorter contains project data and reader database; it does not replace a backup of the books themselves. Restoring the association with another folder checks registered files and creates a separate database.

An independent inventory records actual paths and SHA-256. Comparing inventories finds path and content differences, not proof of textual originality. One-way synchronization copies missing files without replacing conflicts; start with a plan.

Key reports: plan.json, Итог.txt/HTML, books.csv, errors.csv, archives.csv, duplicates.csv, repairs.csv, verification.json/CSV. English Summary EN and Historical books EN supplement Russian reports; diagnostic reasons may remain in Russian.

Check report date and completeness, especially after cancellation. An old successful plan does not prove a new run succeeded. A diagnostic ZIP without SQLite is not a project backup.

RC3 diagnostics

error_candidates.csv compares language, translators, series/number, publisher and year, records both source values, and distinguishes registered exports from sample candidates checked in the current completed audit. Up to eight examples, prioritizing registered files. Author/title matches are not proof of identical translation or edition. No automatic substitution.

New run_summary.json: run ID, timestamps, mode/status, report generation status, filters, counts, current plan and verification, stale-result indicators, deferred records and candidate statistics. Legacy summary.json and other reports remain compatible. A running marker after an unexpected termination is not evidence of success.

Project and diagnostics action: Export compact RC3 summary, containing only run_summary.json and a manifest. Short, full and database backup exports remain available. Failed FB2 extraction includes retry records.

9. Troubleshooting, limitations and safe rollout

If startup fails, check Python/Tcl/Tk and Install_Dependencies.bat. If analysis misses books, check source, selected INPX, genre and language filters. If space is insufficient, change the volume or settings after reanalysis.

If SHA-256 errors are found, do not manually replace damaged files before saving copies and checking the source. XML repair cannot recover missing literary text; a valid hash does not prove an edition is complete.

Do not use RC3 on the only copy of a large library. Run a trial creation, stop, resume, update and verification cycle on a separate small collection. Compare hashes and reports.

Historical RC2 results: 207 distinct passing tests, 247 executions, 40 modules passed in separate Linux/Python 3.13/Xvfb processes. Combined discovery aborted with a Tkinter cleanup error; all five new RC2 tests passed. See TEST_RESULTS_RC2.txt. Other logs are historical. The real rejected v3.5.1 FB2 files were not included. Windows, exFAT, clean installation and full Flibusta/Librusec scale require separate testing.

The project prioritizes preservation and organization of FB2, not universal publishing layout. Full support for other archives and formats is not promised.

10. Transfer selected books

Open the third tab. Select the source ZIP folder and matching INPX. You can copy these paths from Processing. Enter author, title, series, genre or language code. Search uses the index without extracting the whole collection. Results are limited to 1000; refine your query.

Select one or more rows (Ctrl/Shift), a separate export folder and FB2 or FB2.ZIP. Use a flat folder or author/series structure. FB2 bytes are preserved; ZIP uses level 6. Existing files are not overwritten.

Do not choose the managed library or source archive folder. Export is independent and does not update the book registry. Direct archive reading, search without INPX, image optimization and managed database import are not implemented. Maximum FB2 size is 64 MiB. Ambiguous archive or member names block the affected book.

11. Safe testing and migration from 3.5.1

Preparation. Close the old application. Use its project backup action to save SQLite, and retain settings, source ZIPs and INPX. Extract RC3 separately. Never use the only copy of a completed library as a test destination.

Trial project. Select a few source ZIPs from different years, matching INPX if available, and separate empty project and destination folders. Analyze, create, verify, stop and resume; then add another ZIP and update. Check that ordinary and large books open and that no unexplained duplicate writes occur.

Import. Use Reports / project and the SQLite / ZIP / 7z project import action to import the 3.5.1 backup. Select the imported-project filters profile and check paths and settings. For analysis against the existing library, independently protect it from writes if the application and volume permit; otherwise use a separate copy. Do not run Update against the only working copy.

Diagnostics. Preserve the original 3.5.1 report before analyzing in RC3. In the Project and diagnostics window opened by Reports / project, use Export compact RC3 summary. Compare current run status, filters, plan, errors and registered counts. Use the rejected-FB2 export action to extract failed sources in parts; test the extracted copies separately.

Acceptance criteria. No unexplained loss of books, changes to literary text or hashes of previously saved files; deferred books appear in reports; subsequent analysis processes retry records correctly. Full SHA-256 + FB2 verification reads the entire registered library. Decide whether to update the working library only after successful tests and backups. A complete rebuild is not required.
