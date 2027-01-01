#!/usr/bin/env python3
"""ReceiptSyncBaran v1.0 - Local-first receipt & bank statement CSV reconciler.
Zero external dependencies. Zero monthly SaaS fees. Python 3.10+ stdlib only.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

DATE_RE = re.compile(r"(?<!\d)(20\d{2})[-_/.](\d{2})[-_/.](\d{2})(?!\d)")
AMOUNT_RE = re.compile(r"(?:total|amount|paid|usd|eur|try|\$|€)?\s*([0-9]+(?:[.,][0-9]{2}))", re.IGNORECASE)
FILENAME_AMT_RE = re.compile(r"(?:^|[-_\s])([0-9]+[.,][0-9]{2})(?:$|[-_\s\.])")


def parse_date(text: str) -> dt.date | None:
    m = DATE_RE.search(text)
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_amount(raw: str) -> float | None:
    s = raw.strip().replace(" ", "")
    if not s:
        return None
    s = re.sub(r"[^0-9,.\-]", "", s)
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) == 2 and len(parts[1]) == 2:
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    try:
        return round(abs(float(s)), 2)
    except ValueError:
        return None


def scan_receipts(receipts_dir: Path) -> list[dict[str, Any]]:
    receipts: list[dict[str, Any]] = []
    if not receipts_dir.is_dir():
        raise FileNotFoundError(f"Receipts directory not found: {receipts_dir}")

    for path in sorted(p for p in receipts_dir.rglob("*") if p.is_file()):
        if path.name.startswith("."):
            continue
        r_date = parse_date(path.name)
        r_amount: float | None = None
        m_amt = FILENAME_AMT_RE.search(path.stem)
        if m_amt:
            r_amount = parse_amount(m_amt.group(1))

        if (r_date is None or r_amount is None) and path.suffix.lower() in (".txt", ".md", ".json"):
            content = path.read_text(encoding="utf-8", errors="ignore")
            if r_date is None:
                r_date = parse_date(content)
            if r_amount is None:
                for line in content.splitlines():
                    if re.search(r"\b(total|amount|paid)\b", line, re.IGNORECASE):
                        nums = AMOUNT_RE.findall(line)
                        if nums:
                            r_amount = parse_amount(nums[-1])
                            break
                if r_amount is None:
                    nums = AMOUNT_RE.findall(content)
                    if nums:
                        r_amount = parse_amount(nums[-1])

        receipts.append(
            {
                "file": path.name,
                "path": str(path),
                "date": r_date.isoformat() if r_date else None,
                "amount": r_amount,
            }
        )
    return receipts


def load_transactions(csv_path: Path) -> list[dict[str, Any]]:
    txns: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            return txns
        fields = {f.lower().strip(): f for f in reader.fieldnames}
        date_col = fields.get("date") or fields.get("transaction_date") or fields.get("txn_date")
        desc_col = fields.get("description") or fields.get("merchant") or fields.get("vendor") or fields.get("memo")
        amt_col = fields.get("amount") or fields.get("debit") or fields.get("total")
        if not (date_col and amt_col):
            raise ValueError("CSV must contain date and amount columns.")

        for idx, row in enumerate(reader, start=1):
            d = parse_date(row.get(date_col, ""))
            amt = parse_amount(row.get(amt_col, ""))
            if d is None or amt is None:
                continue
            txns.append(
                {
                    "id": idx,
                    "date": d.isoformat(),
                    "description": (row.get(desc_col, "") if desc_col else "").strip(),
                    "amount": amt,
                }
            )
    return txns


def reconcile(
    txns: list[dict[str, Any]],
    receipts: list[dict[str, Any]],
    amount_tol: float = 0.01,
    date_window_days: int = 3,
) -> dict[str, Any]:
    candidates: list[tuple[float, int, int, int]] = []
    for ti, t in enumerate(txns):
        td = dt.date.fromisoformat(t["date"])
        for ri, r in enumerate(receipts):
            if r["amount"] is None or r["date"] is None:
                continue
            rd = dt.date.fromisoformat(r["date"])
            adiff = abs(t["amount"] - r["amount"])
            ddiff = abs((td - rd).days)
            if adiff <= amount_tol and ddiff <= date_window_days:
                candidates.append((round(adiff, 4), ddiff, ti, ri))

    candidates.sort()
    used_t: set[int] = set()
    used_r: set[int] = set()
    matched: list[dict[str, Any]] = []

    for adiff, ddiff, ti, ri in candidates:
        if ti in used_t or ri in used_r:
            continue
        used_t.add(ti)
        used_r.add(ri)
        matched.append(
            {
                "transaction": txns[ti],
                "receipt": receipts[ri],
                "amount_diff": adiff,
                "date_diff_days": ddiff,
            }
        )

    unmatched_txns = [t for i, t in enumerate(txns) if i not in used_t]
    unmatched_receipts = [r for i, r in enumerate(receipts) if i not in used_r]
    missing_total = round(sum(t["amount"] for t in unmatched_txns), 2)

    return {
        "summary": {
            "transactions": len(txns),
            "receipts": len(receipts),
            "matched": len(matched),
            "missing_receipts": len(unmatched_txns),
            "orphan_receipts": len(unmatched_receipts),
            "missing_receipts_total": missing_total,
        },
        "matched": matched,
        "missing_receipts": unmatched_txns,
        "orphan_receipts": unmatched_receipts,
    }


def export_csv(report: dict[str, Any], out_path: Path) -> None:
    cols = ["status", "txn_date", "description", "txn_amount", "receipt_file", "receipt_date", "receipt_amount", "date_diff_days"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for m in report["matched"]:
            t, r = m["transaction"], m["receipt"]
            w.writerow(
                {
                    "status": "MATCHED",
                    "txn_date": t["date"],
                    "description": t["description"],
                    "txn_amount": f"{t['amount']:.2f}",
                    "receipt_file": r["file"],
                    "receipt_date": r["date"],
                    "receipt_amount": f"{r['amount']:.2f}",
                    "date_diff_days": m["date_diff_days"],
                }
            )
        for t in report["missing_receipts"]:
            w.writerow(
                {
                    "status": "MISSING_RECEIPT",
                    "txn_date": t["date"],
                    "description": t["description"],
                    "txn_amount": f"{t['amount']:.2f}",
                    "receipt_file": "",
                    "receipt_date": "",
                    "receipt_amount": "",
                    "date_diff_days": "",
                }
            )
        for r in report["orphan_receipts"]:
            w.writerow(
                {
                    "status": "ORPHAN_RECEIPT",
                    "txn_date": "",
                    "description": "",
                    "txn_amount": "",
                    "receipt_file": r["file"],
                    "receipt_date": r["date"] or "",
                    "receipt_amount": f"{r['amount']:.2f}" if r["amount"] is not None else "",
                    "date_diff_days": "",
                }
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="receiptsyncbaran",
        description="Local-first receipt & bank statement CSV reconciler (stdlib only).",
    )
    sub = parser.add_subparsers(dest="subcmd", required=True)
    p_rec = sub.add_parser("match", help="Reconcile a bank CSV against a receipts folder.")
    p_rec.add_argument("--csv", required=True, help="Bank statement CSV path.")
    p_rec.add_argument("--receipts", required=True, help="Folder containing receipt files.")
    p_rec.add_argument("--amount-tol", type=float, default=0.01)
    p_rec.add_argument("--date-window", type=int, default=3)
    p_rec.add_argument("--out-csv", default=None)
    p_rec.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    txns = load_transactions(Path(args.csv))
    receipts = scan_receipts(Path(args.receipts))
    report = reconcile(txns, receipts, amount_tol=args.amount_tol, date_window_days=args.date_window)

    if args.out_csv:
        export_csv(report, Path(args.out_csv))

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        print(f"Transactions: {s['transactions']} | Receipts: {s['receipts']}")
        print(f"Matched: {s['matched']} | Missing receipts: {s['missing_receipts']} ({s['missing_receipts_total']:.2f}) | Orphan receipts: {s['orphan_receipts']}")
        if report["missing_receipts"]:
            print("Missing receipts for:")
            for t in report["missing_receipts"]:
                print(f"  - {t['date']} | {t['description']} | {t['amount']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
