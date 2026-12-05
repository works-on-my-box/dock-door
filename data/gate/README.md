# data/gate — the files of the dock door

**The day.** Dock Door runs on the contest snapshot as it is, 11 Dec 2026, 09:00 — every time in the contest data is 09:00. Nothing is carried over a weekend. What it adds are the door's own records for that day: supplier notices with label dates, arrival hours, lot numbers, zones and supplier answers.

**Label dates.** label date = promised day + the longest shelf life left among the lots of that item in stock on asOf.

Made by `python3 tools/gate_files.py` from the CrunchCo dataset (`dataset/`, the contest snapshot of Friday 11 Dec 2026) for the day `asOf` (default 2026-12-11; another day: `--as-of YYYY-MM-DD`). No random draws: run it again and the files are the same, byte for byte. `python3 tests/test_gate_numbers.py` and `python3 tests/test_gate_day.py` check them.

| File | What is in it |
|---|---|
| `numbers.json` | Every number of the dock door for the day: `python3 tests/gate_numbers.py --json`. The rules are at the top of `tests/gate_numbers.py`. |
| `day.json` | The recorded day of the door from 09:00: a supplier notice with label dates for every truck in transit, the arrivals of the trucks promised for the day (hour, lot numbers, label dates, zones), one move scan, the damp hours of the sample forecast. The rules are in the file (`rules`). |
| `suppliers.json` | The six suppliers of `suppliers.csv`, each with a placeholder contact (a department and an address at example.com) and the token of its supplier page. |
| `recorded-answers.json` | One recorded supplier answer for every truck that missed its window on that day: who answers, when, and the new date. |
| `salt.txt` | The salt of the tokens. |

**What is ours, what is a scenario, what is the contest's.**
- *The contest data, as it is:* the trucks, their lines and quantities, the committed dates, the deliveries before the day, the lots in stock with their expiry dates, the lower thresholds, the suppliers. Nothing in `dataset/` is changed.
- *Ours, made by rules from the contest data:* the supplier notices with label dates (110 trucks, 184 lines), the lot numbers and zones of the arrivals, the time of the question to a supplier, the supplier answers and their new dates, the placeholder contacts and tokens.
- *Scenario, written as such:* one notice line with a short label (Candy Canes 430 on truck `a4d7b9fc`, 17 days, label date 28 Dec; `"scenario": true`); one damp exception (the Peppermint Bark lot of truck `7ccb5465` is put by the door at 10:40, a damp hour, and moved to the dry room at 11:00; `"scenario": true` on the lot and on the move); the arrival hours (`a4d7b9fc` 09:20, `cbe56f78` 09:40, `5b1c8fb2` 10:20, `7ccb5465` 10:40, `88afe7d8` 11:00). The five trucks promised for 11 Dec arrive on 11 Dec.
- *The forecast:* the saved sample Open-Meteo answer of the app, its first day placed on the door day, so the air is damp (90% or more) from 10:00 to 18:59 and at 20, 21 and 23 o'clock.

**The recorded day.** The trucks promised for asOf arrive that day; every line is a lot `LOT-<asOf>-<first 8 digits of the shipment id>-<line number>` with the label date of its notice. Soft goods (Cookies, Candy) go to the dry room (zone `dry`), since the forecast of the day is damp; the rest to the main floor (`main`). One exception: the first candy lot that arrives in a damp hour is put by the door (`dock`) and moved to the dry room 20 minutes later. A line Sam turned back by the notice is not taken in: its lot is not made.

**Questions to suppliers.** The supplier of a truck that missed its window is asked at 17:00 of the last day of the window (the committed date plus the usual delay, plus the 8 hours of the on-time rule). Silent for more than 24 hours, the question goes to Sam. At 09:00 on 11 Dec this gives: 7 answered, 5 handed to Sam (asked 40 hours before), 4 waiting (asked at 17:00 the day before). Every supplier answers during the day.

**The numbers of the judge's path.** `python3 tests/gate_day.py` (`--json` for all of it) counts them from the contest files and these records; the rules are at the top of the file: the price of turning back the short label, whom to call first, the questions at 09:00, usable stock against the floor after each arrival, "back above the floor on".

**The numbers in one paragraph.** On time is the task 1 rule: delivered at most 8 hours after the committed date. A supplier's usual delay is the 80th percentile of the days its delivered shipments came after the committed date (at least 0). The window of a truck in transit runs from its committed date to that date plus its supplier's usual delay; on the day it is in its window, has missed it, or is due later. Usable stock is the task 2 rule (lots that do not expire within 21 days), compared with the lower threshold of `inventoryThresholds.csv`. Soft goods are the parts of the categories Cookies and Candy.

**Recorded answers.** On asOf the supplier of every truck that missed its window answers once, in the order the windows closed (the earliest first, then by shipment id), at 06:00 plus 30 minutes for each truck answered before it, with the new date asOf plus the supplier's usual delay, at least one day.

**Tokens.** A token is the first 32 hex digits of HMAC-SHA256 of the supplier name, with the text of `salt.txt` as the key. The salt here is the one of the public demo, so its tokens are public too; an installation of its own puts another text into `salt.txt` and runs `python3 tools/gate_files.py` again.
