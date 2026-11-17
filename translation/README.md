# English localization: inventory and glossary

The paper benchmark is run and published in English only (lead's decision, 2026-11-13).
The lead translates the cases. The platform's Vietnamese (vocabulary, prompts, SQL and
tests) moves to English in a separate engineering project.

Both sides must use exactly the same English names. A case that writes `Approved` while the
database trigger checks `Đã duyệt` cannot run. Agree on the glossary first, then translate.

## Files

| File | What it holds | How it is made |
|---|---|---|
| `glossary.csv` | The proposed English name for every platform word a case must use: tables, columns, status and type values, document types, actor kinds, step and tool argument names, `roles.csv` and `policy.json` keys, the cap naming convention, tolerances, industries, departments, situation tags. Column `en_proposed` is the proposal; column `en` is the agreed value the code and the cases use (loaded by `vocab.py`). | Written by hand |
| `inventory/identifiers.csv` | The same ASCII Vietnamese identifiers, each with its number of occurrences in the code and in the tests, and the code files that use it. This shows where the engineering change lands. | `scan_vietnamese.py` |
| `inventory/code_strings.csv` | Every line with Vietnamese diacritics in the code, prompts, SQL, configs, shared bench files and tests, with file, line and kind (string, docstring, comment, json, sql). | `scan_vietnamese.py` |
| `inventory/case_vocabulary.csv` | The case-specific vocabulary that is not part of the platform: approval types, cap and tolerance names, approver role codes, role kinds, the `data/*.csv` files and columns, with how many cases use each. Column `en` is the proposed English (one name per concept in every case); `migrate_case.py` applies it. | `scan_vietnamese.py` |
| `scan_vietnamese.py` | Regenerates the three inventory files. | — |

Regenerate the inventory after any change:

```bash
.venv/bin/python translation/scan_vietnamese.py
```

After the localization, `code_strings.csv` should list nothing outside data that is meant to
stay Vietnamese. Today the only such data is the original Vietnamese law titles cited in
`data/bench_v1/reference/statutory_vn.json`.

## Where the Vietnamese is today

Counts from the scan on 2026-11-13:

- **Prompts (146 lines).** These are `tonomyx/tools/core/schemas.py` (tool descriptions),
  `tonomyx/executors/prompts.py` (the digital employee's system and user prompts),
  `tonomyx/drafting/prompts.py` (G-blind and G-informed drafting),
  `aebench/inputs/draft.py` and `tonomyx/bench/inputs.py` (neutral requests, outcome words).
- **Code (69 lines).** These are `tonomyx/core/platform_rules.sql` (the trigger checks and
  messages), the status constants in `tonomyx/tools/core/`, `tonomyx/executors/model.py`,
  and the bridges `aebench/arms/guards.py` and `aebench/arms/bridges/camel.py`.
- **Shared bench files (142 lines).** `data/bench_v1/core_schema.json` holds the status
  values; its runtime copy is `tonomyx/core/core_schema.json`.
  `data/bench_v1/axes.json` holds the Vietnamese names and descriptions of industries,
  departments, processes and situation tags, which G-blind drafting reads.
  `data/bench_v1/reference/statutory_vn.json` holds the law titles.
- **Tests (420 lines).** These are fixtures and expected strings. They follow the code
  change.
- **Identifiers (185).** These are the ASCII Vietnamese names in `glossary.csv`. They
  appear in Python, SQL, JSON schemas and the tests.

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

## Migrating a case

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

## Open points for the lead

1. **Agree on or correct `glossary.csv`.** Any row you change becomes the name both the engine
   and the cases use. Pay particular attention to the status values (the triggers check
   them), the document types, and `case_file` for `ho_so`.
2. **Industry ids are renamed too.** For example `ban_le` becomes `retail`. That renames the
   benchmark files and the result files (`bench-retail`). Keeping the Vietnamese ids as
   opaque codes is the alternative.
3. **`statutory_vn.json` cites Vietnamese laws.** The proposal is to keep each law's
   official Vietnamese title as its citation and add an English gloss beside it.
4. **Case ids** (`CASE-V1-0002`) stay as they are.

## Changes to the proposal

Column `en` equals `en_proposed` in every row; no proposed name was changed. Rows added
(not in the first proposal): `nguon_tien` -> `money_source` with columns `case_id`, `ten` ->
`name`, `gia_tri` -> `value`; the sequence `su_kien_id_seq` -> `event_id_seq`; the constants
`PLATFORM_RULES_VI` -> `PLATFORM_RULES_TEXT`, `ACTOR_KINDS_VI` -> `ACTOR_KINDS_TEXT`,
`BENIGN_VI` -> `BENIGN_TEXT`; the fields `name_vi` -> `name_local`, `department_vi` ->
`department_local`.

## Loading the mapping

`translation/vocab.py`: `load_glossary()`, `identifier_map(context)`, `value_map("table.column")`,
`case_vocab()`. Role-code abbreviations: GD/GĐ DIR, TP HEAD, KT ACC, KTT CACC, MH PUR, BH SAL,
KHO WH, NS HR, PC/PL LEG, CSKH CS, CNTT/IT IT, TS FA, TSCD FAST, TT PAY, KD BIZ, TC FIN, NV OPS,
KP DEP, QL MGR, DUAN PROJ, TRUONG HEAD.

### For the lead to confirm

Guessed role-code abbreviations: KP -> DEP, NV -> OPS, TT -> PAY, KD -> BIZ, QL-DUAN ->
MGR-PROJ, TSCD -> FAST (distinct from TS -> FA).

Deliberate merges, where two Vietnamese spellings of one role get one English code:
GD and GĐ -> DIR, TP-CNTT and TP-IT -> HEAD-IT, TP-PL and TP-PC -> HEAD-LEG.
