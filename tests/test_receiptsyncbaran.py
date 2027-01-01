import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import receiptsyncbaran as rs


class TestReceiptSyncBaran(unittest.TestCase):
    def test_reconcile_filename_and_text_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rec_dir = root / "receipts"
            rec_dir.mkdir()
            (rec_dir / "2027-01-01_figma_15.00.pdf").write_bytes(b"%PDF-fake")
            (rec_dir / "cloud_invoice.txt").write_text("Invoice Date: 2027-01-02\nTotal: $49.99\n", encoding="utf-8")
            (rec_dir / "2027-01-05_extra_12.50.png").write_bytes(b"png")

            stmt = root / "bank.csv"
            stmt.write_text(
                "date,description,amount\n"
                "2027-01-02,FIGMA,-15.00\n"
                "2027-01-03,CLOUD HOST,49.99\n"
                "2027-01-04,UNKNOWN CAFE,8.75\n",
                encoding="utf-8",
            )
            txns = rs.load_transactions(stmt)
            receipts = rs.scan_receipts(rec_dir)
            report = rs.reconcile(txns, receipts)
            s = report["summary"]
            self.assertEqual(s["matched"], 2)
            self.assertEqual(s["missing_receipts"], 1)
            self.assertEqual(s["orphan_receipts"], 1)
            self.assertEqual(s["missing_receipts_total"], 8.75)

            out_csv = root / "reconciled.csv"
            rs.export_csv(report, out_csv)
            with out_csv.open(encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 4)

    def test_parse_amount_formats(self):
        self.assertEqual(rs.parse_amount("$1,234.56"), 1234.56)
        self.assertEqual(rs.parse_amount("49,99 €"), 49.99)
        self.assertEqual(rs.parse_amount("-12.30"), 12.30)

    def test_date_window_enforced(self):
        txns = [{"id": 1, "date": "2027-01-10", "description": "Test", "amount": 20.0}]
        receipts = [{"file": "r.pdf", "path": "r.pdf", "date": "2027-01-01", "amount": 20.0}]
        report = rs.reconcile(txns, receipts, date_window_days=3)
        self.assertEqual(report["summary"]["matched"], 0)
        self.assertEqual(report["summary"]["missing_receipts"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
