# csv-to-qbo

Convert a bank or credit-card CSV export into a QuickBooks-compatible **OFX 1.0.2** file (`.qbo`), using only the Python standard library.

QuickBooks Online and QuickBooks Desktop both import OFX 1.0.2. A `.qbo` file is simply an OFX 1.0.2 document with a different extension — which is why most "QBO converter" bugs are really OFX bugs.

```
statement.csv  ->  statement.qbo  ->  QuickBooks  ->  Bank Feeds / import
```

## Quick start

```bash
python csv_to_qbo.py statement.csv -o statement.qbo \
    --account-id 1234567890 \
    --account-type CHECKING \
    --currency USD \
    --bank-id 3000
```

Then in QuickBooks Online: **Bookkeeping → Transactions → Bank transactions → Upload from file**, pick the account, and upload `statement.qbo`.

```
$ python csv_to_qbo.py example.csv -o example.qbo --account-id 9999
4 transactions -> example.qbo (0 rows skipped)
```

## What it handles

| Input mess | What the script does |
| --- | --- |
| `(45.00)`, `45.00-`, `1,234.56`, `$1,234.56` | normalised to a signed `TRNAMT` |
| `2026-12-15`, `12/15/2026`, `15/12/2026`, `20261215` | parsed to `YYYYMMDD` (use `--dayfirst` for `dd/mm`) |
| header names you did not choose | matched case-insensitively, or pinned with `--date-col/--amount-col/--memo-col` |
| re-importing the same statement | identical `FITID`s, so QuickBooks skips duplicates instead of doubling the ledger |
| non-ASCII characters in memos | escaped and written as ASCII |

## The four fields that decide whether the import works

Most failed imports are not data problems. They are these four fields.

**`FITID`** — the transaction id QuickBooks deduplicates on. A counter (`1, 2, 3…`) collides on the second import and silently drops rows. This script derives it from `date|amount|memo|account` via SHA-1, so the same statement always produces the same ids.

**`ACCTID` / `ACCTTYPE`** — which account the statement belongs to. If `ACCTID` does not match the account you import into, QuickBooks offers to create a new one, which is how people end up with `Checking 2`. Keep it stable.

**`INTU.BID`** — Intuit's bank id. Unknown values push the importer into a generic flow and, on some builds, stop the account from mapping at all. `3000` is the widely used generic-bank value and the safe default.

**`DTSERVER` / `DTASOF`** — OFX timestamps in `YYYYMMDDHHMMSS.XXX[+TZ]`. A human-readable date here produces a file that looks fine and imports as empty.

Three more that bite people: OFX has a single signed `AMT` (no debit/credit flag), `DTUSER` must be `YYYYMMDD` with no separators, and the file should be plain ASCII — a UTF-8 BOM before `OFXHEADER` breaks the header parse on some QuickBooks builds.

## Sanity check before importing

- every `FITID` in the file is unique (the script refuses to build the file otherwise)
- the sum of all `TRNAMT` values matches the statement's net change
- `CURDEF` is set, or QuickBooks assumes your home currency
- the transaction date range matches `DTASOF`

## Limits

- one account per file; run it once per account
- no QFX/OFX/PDF input — this tool starts from CSV (see below if that is what you have)
- no QuickBooks API integration; it produces a file you import yourself

## If you would rather not run Python

[BankFeedTools](https://bankfeedtools.com/) does the same mapping in the browser — CSV, XLSX, OFX, QFX and QIF in, `.QBO` or QuickBooks Desktop `.IIF` out — with no upload, so the statement never leaves the machine. This repo is the script-sized version of the same idea for people who want to read or fork the logic.

Related reading: [A .QBO file is just OFX: the four fields that decide whether your QuickBooks import works](https://dev.to/bankfeedtools/a-qbo-file-is-just-ofx-the-four-fields-that-decide-whether-your-quickbooks-import-works-37d8)

## License

MIT — see [LICENSE](LICENSE).
