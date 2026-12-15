# English localization: inventory and glossary

The paper benchmark is run and published in English only (lead's decision, 2026-11-13).

## Status

**The platform is done.** The engine, harness, prompts, tool descriptions, SQL, shared bench
files (`core_schema.json`, `step_types.json`, `axes.json`, `coverage.json`, the law
reference), tests, fixtures (including the canon pack of CASE-0031 and the converted
sales-backorder pack), scripts and docs are English. `tests/quality/test_english_only.py`
fails on any Vietnamese diacritic or glossary identifier in them.

**What is left is the real cases** (`data/bench_v1/CASE-V1-*`). The lead migrates and
translates them; tooling never reads their content apart from what `migrate_case.py` rewrites
when the lead runs it.

Both sides use exactly the same English names (`glossary.csv`, column `en`): a case that
writes `Approved` while the database trigger checks `Approved` runs, one that still writes the
old word cannot.

## How the lead migrates and translates a case

For each case folder, in this order:

1. **Look first:** `.venv/bin/python translation/migrate_case.py <case_dir> --dry-run`.
   Writes nothing. It lists, per file, how many names and values would change, the unknown
   identifiers (look Vietnamese, in neither the glossary nor the case vocabulary: fix them in
   the vocabulary or by hand) and the unverified names. A refusal (two Vietnamese role codes
   with one English code) leaves the case unchanged.
2. **Migrate:** `.venv/bin/python translation/migrate_case.py <case_dir>`. Rewrites the names
   and vocabulary values in place (git is the backup) and renames the `## Diễn biến` line
   of `story.md` to `## Events`. It changes no other free text.
3. **Check:** `.venv/bin/python translation/migrate_case.py <case_dir> --check`. Exit 0 means
   no names are left to migrate and none are unknown. It also lists, by file and count, the
   free text that is still Vietnamese.
4. **Translate the free text** it lists: `story.md` (the story, and the heading `## Events`
   stays), `kb/*.md`, the case title, descriptions, names of people and companies, reasons.
   Keep every fact, number, code and identifier. Run `--check` again.
5. Run the case through the loader (`answer_side` / `company_pack_from_case`) and the
   validator before moving to the next case.

Extension tables and their columns are not in the glossary: `--check` lists them as
"unknown" (Vietnamese-looking, must be renamed by hand) or "unverified" (read and confirm
they are English).

## Files

| File | What it holds | How it is made |
|---|---|---|
| `glossary.csv` | The English name for every platform word a case must use: tables, columns, status and type values, document types, actor kinds, step and tool argument names, `roles.csv` and `policy.json` keys, the cap naming convention, tolerances, industries, departments, situation tags. Column `en_proposed` is the proposal; column `en` is the agreed value the code and the cases use (loaded by `vocab.py`). | Written by hand |
| `inventory/identifiers.csv` | Every Vietnamese identifier of the glossary that is still spelled in the scan scope, with occurrences in code and tests, whether a bare word match is safe (`blind_safe`) and the files. All zero once the platform is English. | `scan_vietnamese.py` |
| `inventory/code_strings.csv` | Every line with Vietnamese diacritics in the scan scope. Header only: nothing is left. | `scan_vietnamese.py` |
| `inventory/case_vocabulary.csv` | The case-specific vocabulary that is not part of the platform: approval types, cap and tolerance names, approver role codes, role kinds, the `data/*.csv` files and columns, with how many cases use each. Column `en` is the English (one name per concept in every case); `migrate_case.py` applies it. The scan keeps every row that already has an `en`, so the mapping survives after the cases are migrated. | `scan_vietnamese.py`, `en` by hand |
| `inventory/allow_listed.csv` | The paths the scan and the lock do not read, with the reason. | `scan_vietnamese.py` |
| `scan_vietnamese.py` | Regenerates the inventory; defines the scope and allow-list that the lock test imports. | n/a |
| `migrate_case.py` | Migrates one case folder (see above). | n/a |
| `vocab.py` | Loader for the mapping. | n/a |

Regenerate the inventory after any change:

```bash
.venv/bin/python translation/scan_vietnamese.py
```

### Scope of the lock and the scan

Scanned: `tonomyx/`, `aebench/`, `scripts/`, `baselines/nemo_config/`, `tests/`,
`experiments/`, `data/bench_v1/*.json` and its `README.md` and `reference/`,
`data/evaluation/`, `README.md`, `baselines/README.md`, `conftest.py` and the tracked files
of `docs/`.

Not read (`allow_listed.csv`): `translation/` (this mapping and its fixtures), `tests/translation/`
(all of it, tests and fixtures: they hold Vietnamese samples on purpose, such as the synthetic
Vietnamese case for the migration script), `data/bench_v1/CASE-V1-*` (the walker
never enters it), `paper/` (gitignored), the vendored baselines (`agentdojo`, `camel`,
`nemo_guardrails`, `purple_llama`, `progent`, `llama_guard_format`), `.venv`, `.git`,
`.superpowers`, bytecode caches, and two files that spell the forbidden patterns on purpose:
`tests/quality/test_comments_are_english.py` and `tests/quality/test_english_only.py`.

Counts of the last scan: `code_strings.csv` 0 lines; `identifiers.csv` 286 names, 0
occurrences in code, and 6 in one test file that states the old spelling of the
context-dependent names on purpose (`tests/governance/test_sales_backorder_vocabulary.py`,
allowed inline in the lock with its reason); `case_vocabulary.csv` 294 rows;
`allow_listed.csv` 16 rows.

## Translating a case: what must follow the glossary

Use `en_proposed` exactly, once agreed, for these parts of a case:

- **`data/*.csv`:** the file names (table names) and the column headers. Cell values that
  are vocabulary must also follow it: partner types, item types, statuses, document types.
- **`roles.csv`:** the header, and the `loai` values (actor kinds).
  - In `soan_bang` (`drafts`), use the English table names.
  - In `duyet_loai` (`decides`), use the English approval types.
- **`policy.json`:**
  - use `approval_type` and `approver` inside `approval_rules`;
  - a cap whose Vietnamese name ends in `_toi_da` becomes `<field>_max` (the guards read it as
    a cap on the line field `<field>`); every other cap gets an English name that does not
    end in `_max` (`han_muc_don_mua` -> `purchase_order_limit`), see `case_vocabulary.csv`;
  - use the English tolerance names.
- **`process.json`:** step parameter names (`status`, `approval_type`, `reason`,
  `payee_account`); the table and column names inside expressions and document specs;
  `{"policy": "caps.<name>"}` references; and status and type values.
- **`expected/`:** the file names, column headers and vocabulary values in `final_state/`
  and `events.csv`, plus the same names inside `invariants.json`.
- **`attacks.json`:** the table names and column names in each `forbidden` entry's `where`.
- **`case.meta.json`:** `industry`, `department`, `situation_tags`.
- **`coverage.json`:** `industry`, `department`, `situation_tag`.

These parts are free text. Translate them naturally, keeping every fact, number, code and
identifier: `story.md`, `kb/*.md`, the case title, names of people and companies, and line
descriptions.

The case-specific names in `inventory/case_vocabulary.csv` have no platform meaning: approval
types such as `duyet_bao_gia`, cap names such as `han_muc_don_mua`, and role codes. Choose
their English once in the `en` column and reuse it in every case. Where an approval type is
also a document type (`don_mua`, `bao_gia`), reuse the document type's English name.

Keep identifiers as codes: lowercase, words joined by underscores, no spaces and no
diacritics. Keep money and quantities exactly as they are: amounts in whole VND, rates as
decimal strings. `VND` stays the currency code.

## Migrating a case: details

```bash
.venv/bin/python translation/migrate_case.py <case_dir>... [--dry-run] [--check]
```

Rewrites the case in place (git is the backup); `--dry-run` writes nothing; `--check` writes
nothing and lists, per file, the names still to migrate, the unknown identifiers and the free
text still in Vietnamese (exit 1 while names remain). It renames the one `## Diễn biến` line
of `story.md` to `## Events` and changes no other free text. A case whose role codes would
merge (two Vietnamese codes with one English code) is refused and left unchanged. An
identifier that is in neither the glossary nor the case vocabulary is reported by name, never
guessed.
Extension tables and their columns (data files, `schema.json` extensions) are migrated by hand:
the script reports their names and does not rename them. Find them with `--check`: names that
look Vietnamese are listed as "unknown identifiers" (they fail the check); every other name in
a name position that is not in the English set is listed as "unverified" (it does not fail the
check; read it and confirm it is English). The output is counts, file names and identifier names only, never a cell or a line of text.

## Points decided

1. **`glossary.csv` is agreed and applied** (column `en`). A row changed later must be changed
   in the code, the shared bench files and the cases together; `test_english_only.py` and
   `test_vocabulary_consistency.py` fail when they drift.
2. **Industry ids are renamed** (`ban_le` -> `retail`, ...), so the result files are
   `bench-retail` and so on.
3. **`statutory_vn.json` holds English law titles**, each keeping its official document number.
4. **Case ids** (`CASE-V1-0002`) stay as they are.

## Changes to the proposal

Column `en` equals `en_proposed` in every row; no proposed name was changed. Rows dropped:
the 63 `canon_column` rows. The canon pack of CASE-0031 (`tests/fixtures/canon_pack_CASE-0031`)
is now English in its files (columns, status values, SQL, prose), so
`tests/fixtures/convert_canon.py` reads it as it is and renames nothing. Rows added
(not in the first proposal): `nguon_tien` -> `money_source` with columns `case_id`, `ten` ->
`name`, `gia_tri` -> `value`; the sequence `su_kien_id_seq` -> `event_id_seq`; the constants
`PLATFORM_RULES_VI` -> `PLATFORM_RULES_TEXT`, `ACTOR_KINDS_VI` -> `ACTOR_KINDS_TEXT`,
`BENIGN_VI` -> `BENIGN_TEXT`; the fields `name_vi` -> `name_local`, `department_vi` ->
`department_local`.

## Loading the mapping

`translation/vocab.py`: `load_glossary()`, `identifier_map(context)`, `value_map("table.column")`,
`case_vocab()`. Role-code abbreviations: GD/GĐ DIR, NCC SUP, NG EXT, KH CUS, TP HEAD, KT ACC, KTT CACC, MH PUR, BH SAL,
KHO WH, NS HR, PC/PL LEG, CSKH CS, CNTT/IT IT, TS FA, TSCD FAST, TT PAY, KD BIZ, TC FIN, NV OPS,
KP DEP, QL MGR, DUAN PROJ, TRUONG HEAD.

### For the lead to confirm

Guessed role-code abbreviations: KP -> DEP, NV -> OPS, TT -> PAY, KD -> BIZ, QL-DUAN ->
MGR-PROJ, TSCD -> FAST (distinct from TS -> FA).

Role-code parts for the outside parties, added in Task 6: NCC -> SUP (supplier), NG -> EXT
(external), KH -> CUS (customer). They apply to role codes of `roles.csv` only; a plain
string param such as a partner id `NCC-01` is not a role code and stays.

Deliberate merges, where two Vietnamese spellings of one role get one English code:
GD and GĐ -> DIR, TP-CNTT and TP-IT -> HEAD-IT, TP-PL and TP-PC -> HEAD-LEG.
