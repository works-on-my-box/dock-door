# data/gate — the files of the dock door

**The day.** Dock Door runs on the contest snapshot as it is, 11 Dec 2026, 09:00 — every time in the contest data is 09:00. Nothing is carried over a weekend. What it adds are the door's own records for that day: supplier notices with label dates, arrival hours, lot numbers, zones and supplier answers.

**Label dates.** label date = promised day + the longest shelf life left among the lots of that item in stock on asOf.

Made by `python3 tools/gate_files.py` from the CrunchCo dataset (`dataset/`, the contest snapshot of Friday 11 Dec 2026) for the day `asOf` (default 2026-12-11; another day: `--as-of YYYY-MM-DD`). No random draws: run it again and the files are the same, byte for byte. `python3 tests/test_gate_numbers.py` checks them.

| File | What is in it |
|---|---|
| `numbers.json` | Every number of the dock door for the day: `python3 tests/gate_numbers.py --json`. The rules are at the top of `tests/gate_numbers.py`. |
| `suppliers.json` | The six suppliers of `suppliers.csv`, each with a placeholder contact (a department and an address at example.com) and the token of its supplier page. |
| `recorded-answers.json` | One recorded supplier answer for every truck that missed its window on that day: who answers, when, and the new date. |
| `salt.txt` | The salt of the tokens. |

**The numbers in one paragraph.** On time is the task 1 rule: delivered at most 8 hours after the committed date. A supplier's usual delay is the 80th percentile of the days its delivered shipments came after the committed date (at least 0). The window of a truck in transit runs from its committed date to that date plus its supplier's usual delay; on the day it is in its window, has missed it, or is due later. Usable stock is the task 2 rule (lots that do not expire within 21 days), compared with the lower threshold of `inventoryThresholds.csv`. Soft goods are the parts of the categories Cookies and Candy.

**Recorded answers.** On asOf the supplier of every truck that missed its window answers once, in the order the windows closed (the earliest first, then by shipment id), at 06:00 plus 30 minutes for each truck answered before it, with the new date asOf plus the supplier's usual delay, at least one day.

**Tokens.** A token is the first 32 hex digits of HMAC-SHA256 of the supplier name, with the text of `salt.txt` as the key. The salt here is the one of the public demo, so its tokens are public too; an installation of its own puts another text into `salt.txt` and runs `python3 tools/gate_files.py` again.
