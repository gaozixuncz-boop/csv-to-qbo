#!/usr/bin/env python3
"""
csv_to_qbo.py — turn a bank/credit-card CSV export into a QuickBooks-compatible
OFX 1.0.2 file (.qbo), using nothing but the standard library.

QuickBooks Online and QuickBooks Desktop both import OFX 1.0.2. A ".qbo" file is
just an OFX 1.0.2 document with a different extension. This script builds the
minimum valid structure and gets the four fields that decide import success right:

  FITID      stable, content-derived transaction id (so re-imports dedupe)
  ACCTID     stable account identifier
  INTU.BID   Intuit bank id (3000 = generic bank)
  DTSERVER   OFX timestamp format YYYYMMDDHHMMSS[.XXX][+TZ]

Usage:
    python csv_to_qbo.py statement.csv -o statement.qbo \
        --account-id 1234567890 --account-type CHECKING \
        --currency USD --bank-id 3000

CSV requirements: a header row with at least a date column and an amount column.
Column names are matched case-insensitively against common variants, or you can
pass them explicitly with --date-col / --amount-col / --memo-col.

Amounts: "45.00", "-45.00", "(45.00)", "45.00-", "1,234.56" and "$1,234.56"
are all accepted. Money leaving the account becomes negative.

Dates: 2026-12-15, 12/15/2026, 15/12/2026 (use --dayfirst), 20261215.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
import sys
from datetime import datetime, timezone

DATE_COLUMNS = ("date", "transaction date", "posted date", "post date", "trans date")
AMOUNT_COLUMNS = ("amount", "transaction amount", "debit/credit", "value")
MEMO_COLUMNS = ("description", "memo", "payee", "details", "narrative", "name")

ACCOUNT_TYPES = ("CHECKING", "SAVINGS", "CREDITLINE", "MONEYMRKT", "CREDITCARD")


def pick_column(fieldnames, candidates, explicit=None):
    if explicit:
        for name in fieldnames:
            if name.strip().lower() == explicit.strip().lower():
                return name
        raise SystemExit(f"column not found: {explicit}")
    lowered = {name.strip().lower(): name for name in fieldnames}
    for candidate in candidates:
        if candidate in lowered:
            return lowered[candidate]
    for key, original in lowered.items():
        for candidate in candidates:
            if candidate in key:
                return original
    return None


def parse_amount(raw: str) -> float:
    text = (raw or "").strip().replace("\u00a0", " ")
    if not text:
        raise ValueError("empty amount")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    if text.endswith("-"):
        negative, text = True, text[:-1]
    text = re.sub(r"[^0-9.,\-+]", "", text)
    if text.startswith("-"):
        negative, text = True, text[1:]
    text = text.replace(",", "")
    if not text or text in {".", "-"}:
        raise ValueError(f"unparseable amount: {raw!r}")
    value = float(text)
    return -value if negative else value


def parse_date(raw: str, dayfirst: bool = False) -> datetime:
    text = (raw or "").strip()
    if not text:
        raise ValueError("empty date")
    text = text.split(" ")[0].split("T")[0]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%m/%d/%Y", "%m-%d-%Y", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    if dayfirst:
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
    raise ValueError(f"unparseable date: {raw!r}")


def make_fitid(posted: str, amount: float, memo: str, account_id: str) -> str:
    """Content-derived id: the same row imported twice yields the same FITID,
    so QuickBooks skips it instead of duplicating the transaction."""
    raw = f"{posted}|{amount:.2f}|{memo.strip()}|{account_id}".encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:20].upper()


def ofx_datetime(moment: datetime, tz_offset_hours: int = 0) -> str:
    sign = "+" if tz_offset_hours >= 0 else "-"
    return moment.strftime("%Y%m%d%H%M%S") + f".000[{sign}{abs(tz_offset_hours)}:GMT]"


def escape(text: str) -> str:
    """OFX 1.0.2 is SGML-ish, but several importers choke on unescaped & < >."""
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .strip()
    )


def build_ofx(rows, args) -> str:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    stamps = [row["date"] for row in rows]
    start = min(stamps).strftime("%Y%m%d")
    end = max(stamps).strftime("%Y%m%d")
    balance = sum(row["amount"] for row in rows)

    body = []
    for row in rows:
        body.append(
            "<STMTTRN>\n"
            f"<TRNTYPE>{'DEBIT' if row['amount'] < 0 else 'CREDIT'}\n"
            f"<DTPOSTED>{row['date'].strftime('%Y%m%d')}\n"
            f"<TRNAMT>{row['amount']:.2f}\n"
            f"<FITID>{row['fitid']}\n"
            f"<NAME>{escape(row['memo'][:64])}\n"
            f"<MEMO>{escape(row['memo'][:255])}\n"
            "</STMTTRN>\n"
        )

    return (
        "OFXHEADER:100\n"
        "DATA:OFXSGML\n"
        "VERSION:102\n"
        "SECURITY:NONE\n"
        "ENCODING:USASCII\n"
        "CHARSET:1252\n"
        "COMPRESSION:NONE\n"
        "OLDFILEUID:NONE\n"
        "NEWFILEUID:NONE\n"
        "\n"
        "<OFX>\n"
        "<SIGNONMSGSRSV1>\n"
        "<SONRS>\n"
        "<STATUS>\n"
        "<CODE>0\n"
        "<SEVERITY>INFO\n"
        "</STATUS>\n"
        f"<DTSERVER>{ofx_datetime(now)}\n"
        "<LANGUAGE>ENG\n"
        "<FI>\n"
        f"<ORG>{escape(args.org)}\n"
        f"<FID>{args.bank_id}\n"
        "</FI>\n"
        "</SONRS>\n"
        "</SIGNONMSGSRSV1>\n"
        "<BANKMSGSRSV1>\n"
        "<STMTTRNRS>\n"
        "<TRNUID>1\n"
        "<STATUS>\n"
        "<CODE>0\n"
        "<SEVERITY>INFO\n"
        "</STATUS>\n"
        "<STMTRS>\n"
        f"<CURDEF>{args.currency}\n"
        "<BANKACCTFROM>\n"
        f"<BANKID>{args.bank_id}\n"
        f"<ACCTID>{escape(args.account_id)}\n"
        f"<ACCTTYPE>{args.account_type}\n"
        "</BANKACCTFROM>\n"
        "<BANKTRANLIST>\n"
        f"<DTSTART>{start}\n"
        f"<DTEND>{end}\n"
        + "".join(body) +
        "</BANKTRANLIST>\n"
        "<LEDGERBAL>\n"
        f"<BALAMT>{balance:.2f}\n"
        f"<DTASOF>{ofx_datetime(now)}\n"
        "</LEDGERBAL>\n"
        "</STMTRS>\n"
        "</STMTTRNRS>\n"
        "</BANKMSGSRSV1>\n"
        "</OFX>\n"
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Convert a bank CSV export to a QuickBooks OFX/QBO file.")
    parser.add_argument("csv_path")
    parser.add_argument("-o", "--out", default="statement.qbo")
    parser.add_argument("--account-id", required=True, help="account number or any stable id")
    parser.add_argument("--account-type", default="CHECKING", choices=ACCOUNT_TYPES)
    parser.add_argument("--currency", default="USD")
    parser.add_argument("--bank-id", default="3000", help="INTU.BID; 3000 = generic bank")
    parser.add_argument("--org", default="BANK", help="FI ORG name")
    parser.add_argument("--dayfirst", action="store_true", help="parse dd/mm/yyyy dates")
    parser.add_argument("--date-col")
    parser.add_argument("--amount-col")
    parser.add_argument("--memo-col")
    args = parser.parse_args(argv)

    with open(args.csv_path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise SystemExit("CSV has no header row")
        date_col = pick_column(reader.fieldnames, DATE_COLUMNS, args.date_col)
        amount_col = pick_column(reader.fieldnames, AMOUNT_COLUMNS, args.amount_col)
        memo_col = pick_column(reader.fieldnames, MEMO_COLUMNS, args.memo_col)
        if not date_col or not amount_col:
            raise SystemExit(f"could not find date/amount columns in {reader.fieldnames}")

        rows, skipped = [], 0
        for line in reader:
            try:
                moment = parse_date(line.get(date_col, ""), args.dayfirst)
                amount = parse_amount(line.get(amount_col, ""))
            except ValueError:
                skipped += 1
                continue
            memo = (line.get(memo_col, "") if memo_col else "") or ""
            rows.append({
                "date": moment,
                "amount": amount,
                "memo": memo,
                "fitid": make_fitid(moment.strftime("%Y%m%d"), amount, memo, args.account_id),
            })

    if not rows:
        raise SystemExit("no usable transactions found")

    seen = set()
    for row in rows:
        if row["fitid"] in seen:
            raise SystemExit(f"duplicate FITID inside input: {row['fitid']}")
        seen.add(row["fitid"])

    with open(args.out, "w", encoding="ascii", errors="replace", newline="\n") as handle:
        handle.write(build_ofx(rows, args))

    print(f"{len(rows)} transactions -> {args.out} ({skipped} rows skipped)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
