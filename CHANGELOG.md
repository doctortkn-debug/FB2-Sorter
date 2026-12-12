# Changelog

## 4.1 RC3
- Explicit UTF-8 decoding in run-summary regression tests on Windows.
- Isolate synthetic snapshot restoration fixtures from the Windows separate-drive policy; add a separate negative test of that safety rule. Production restoration logic is unchanged.
- Release labels and bilingual documentation refreshed; database schema and error-review versions unchanged.
- Windows CI revalidation and real two-volume restoration remain pending.

## 4.1 RC2
- Independent error-review version and retry of old failed FB2s.
- Local deterministic preparation failures and size mismatches deferred without stopping unrelated writes; integrity failures remain blocking.
- Alternative edition metadata and actual output verification status; no automatic replacement.
- Compact diagnostics and run-specific report status.
- Updated Russian and English manuals; five new regression tests.

## 4.1 RC1
- FB2 repair, project migration, reader, selective export, verification and diagnostics improvements accumulated in the 4.1 development line.

## 3.5.1
- Previous version used for a large real-world library transfer. No claim that RC2 has repeated this full transfer.
