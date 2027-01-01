# ReceiptSyncBaran

Local-first receipt and bank-statement CSV reconciler for freelancers and small teams.
Zero external dependencies. Zero monthly SaaS fees. Python 3.10+ stdlib only.

## Features
- Extracts dates and amounts from receipt filenames (e.g. 2027-01-01_figma_15.00.pdf) and text/markdown/json receipts
- Parses US and EU currency amount formats automatically
- Deterministic 1-to-1 greedy matching within configurable amount tolerance and date window
- Reports matched items, missing receipts (with total sum), and orphan receipts
- Exports reconciled CSV and JSON reports

## Usage
    python3 receiptsyncbaran.py match --csv bank.csv --receipts ./receipts --out-csv reconciled.csv
    python3 receiptsyncbaran.py match --csv bank.csv --receipts ./receipts --date-window 5 --json

## Tests
    python3 -m unittest discover -s tests -v

## License
MIT License - Baran Avisat (2027)
