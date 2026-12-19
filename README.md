# BillClerk

BillClerk checks supplier invoices before a company pays them. You give it an invoice (a PDF, a scan or a phone photo), it reads it, runs the checks an experienced accounts clerk would, and tells you in one line whether to pay, hold or reject it, and why. It only asks a person when something needs judgment.

It was built for Zamp's PS-1 case study: *invoice PDF in, decision out*.

**Try it live:** [himank09.github.io/BillClerk](https://himank09.github.io/BillClerk/) (opens instantly and wakes the server) · App: [billclerk.onrender.com](https://billclerk.onrender.com/) · Code: [github.com/himank09/BillClerk](https://github.com/himank09/BillClerk)

![A correct invoice passed for payment, with the invoice beside it](docs/screenshots/03-pay.webp)

## Results

Measured on 19 December 2026 with `python scripts/score.py --fresh`: every bill read live by Gemini on the free tier, nothing taken from saved readings.

| | Version 1.1 (`gemini-3.6-flash` first) | **Version 2.0 (model switching)** |
|---|---|---|
| Right decision, 51 bills (13 examples + 38 test bills) | 51/51 | **51/51** |
| Reading time, typical bill | 15.8 s | **2.3 s** |
| 90% of bills read within | 29.9 s | **2.9 s** |
| Slowest bill | 211 s | **15.7 s** |
| Gemini calls that failed (busy, over the limit, retired model) | 170 of 219 | **4 of 54** |

On the 13 examples, every key field (GSTINs, invoice number, date, order number, total, bank account, line items) was read right, with one exception. On example 12, the invoice with a line added by pen, the model counts the added ₹4,500 line in the subtotal. BillClerk still holds that bill for the handwritten change, so the decision is right. The run's full record, bill by bill, is written to `scores/`.

## How it decides

The AI reads, the rules decide.

Gemini only does the reading: it turns the invoice into fields like vendor, GSTIN, invoice number, line items and totals. Every decision after that comes from plain rules in code, so the same invoice always gets the same answer and every answer can be explained. The AI's reading is checked too: the arithmetic has to add up, the GSTIN has to pass its check digit, and the items have to match the purchase order.

Each invoice goes through nine steps:

1. **Receive.** Is it a PDF or a photo, and can it be opened?
2. **Read.** Gemini pulls out the fields. Digital PDFs send their text, scans and photos send the image. Anything that isn't an invoice (a CV, a report) is rejected here.
3. **Check the document.** Required details present, numbers add up, GSTIN valid, billed to us, no handwritten changes.
4. **Check the vendor.** Approved vendor, not blocked, and the bank account matches the one on file. Vendors are matched by GSTIN, or by phone number or name when there isn't one.
5. **Check GST.** Same state means CGST + SGST, different states means IGST, and the amount must match the rate.
6. **Find the purchase order.** Use the one quoted, or work it out from the vendor's open orders if none is quoted.
7. **Check for duplicates.** Compare with invoices already in the records, ignoring how the number or date is written.
8. **Match the order.** Prices, quantities, and the running total billed against the order so far.
9. **Decide.** Reject, hold or pay, with the reason, the next step and draft emails to the vendor or the team.

## Screenshots

| | |
|---|---|
| ![Home page](docs/screenshots/01-home.webp) **Home.** Drop in a PDF, scan or photo. | ![Guided tour and examples](docs/screenshots/02-examples.webp) **Guided tour.** Twelve examples, one problem each. |
| ![Duplicate rejected](docs/screenshots/04-duplicate-rejected.webp) **Rejected.** Invoice 01 sent again as a scan, with its number written differently. | ![Bank account changed](docs/screenshots/05-bank-changed-hold.webp) **On hold.** A request to pay a new bank account. |
| ![Hand-written bill from a small shop](docs/screenshots/06-small-shop-needs-buyer.webp) **Small shop.** A photo of a hand-written bill waits for the buyer to confirm the goods arrived. | ![History](docs/screenshots/07-history.webp) **History.** What's ready to pay, on hold, rejected and saved. |
| ![Audit trail](docs/screenshots/08-audit-trail.webp) **Audit trail.** Every decision and its reason, kept even after files are deleted. | ![Rules page](docs/screenshots/09-rules.webp) **Rules.** Every reason in plain words, with what to do. |

<img src="docs/screenshots/10-phone.webp" alt="BillClerk on a phone" width="260"> On a phone: a same-state invoice charged IGST, held with the next step.

## What else it does

- **Short reasons, full rules.** The result card says what to do and gives the reason in a word or two ("Bank account changed", "Over the order"). Each reason links to its rule on the Rules page, which explains in plain words why it matters and what to do, so anyone can follow a decision without knowing GST or accounting. The bill's own specifics (which numbers, which amounts) are in the list of checks below the card.
- **Nothing changes until you say so.** Checking an invoice records nothing. *Save to records* is the human sign-off: only saved invoices count when spotting duplicates or adding up what's been billed against an order. That includes a held invoice someone saves, since holds are usually cleared later (a manager signs off, the buyer confirms). *Undo* takes it back.
- **Audit trail.** Every decision is kept permanently with its reasons, the rules in force at the time and a fingerprint of the file. If a vendor asks months later why an invoice was rejected, the answer is there, even if the file was deleted. *Find by file* matches a disputed file to its decision without storing it.
- **Uploads don't pile up.** An upload you haven't saved can be deleted with one click, and is deleted automatically after 24 hours anyway.
- **Small shops count too, judged the way a careful clerk would.** Not every supplier has a GSTIN or prints proper invoices. A thread shop's hand-filled bill book, a cash memo, a shop whose GST registration is still being processed: all valid bills, but there's little on them that can be proved, and they're the easiest to fake. So instead of trusting the bill, BillClerk makes sure of three things:
  - **We got the goods.** Never paid on the bill alone: whoever bought the goods presses *Confirm received*, and their name goes into the audit trail.
  - **The money reaches the real shop.** Payment goes only to the UPI ID or bank account on file, never one written on a bill. So even a fake bill can't send money anywhere else.
  - **Nothing is paid twice, or too much.** Bills from one shop on the same day are added up (₹6,000 without an order, ₹10,000 in cash), there's a ₹25,000 monthly limit per shop, and a bill marked paid at the counter isn't paid again: the staff member who paid is repaid instead.

  Then it counts what looks off. **Small things:** a phone number one digit off, a bill number that looks like it's from a second bill book, three books in use at once, a much bigger bill than usual. **Serious things:** a completely different phone number, a bill number out of order with the same bill book's other bills (numbers are compared within one financial year, since books start again in April), an amount in words that doesn't match the figures. Nothing or one small thing: the buyer confirms. Two small things: someone also calls the shop on the number on file. Three small things or one serious thing: held. A second number checked by phone can be added to the shop's file.

  This follows how expense tools and petty-cash systems handle receipts: a person vouches for small purchases, limits apply per day and per month as well as per bill, and payment only goes to verified details.
- **A second look at hand-written dates.** A hand-written year is easy to misread (a 6 taken for a 4 turns a new bill into a two-year-old one). If a hand-written bill's date comes out impossible, BillClerk reads just the date again, carefully. If the two readings disagree, it says "date unclear" and a person checks, instead of rejecting a genuine bill as stale. Bill books that write GST as one more line ("GST 18% … 621") are understood too.

## The models, and what happens when Google is busy

Gemini only reads the invoice; the rules decide. A small task like reading one bill doesn't need the biggest model. It needs one that's fast and almost always available, so the default is the free tier's lightest model.

| Order | Model | Why it's there |
|---|---|---|
| 1 (default) | `gemini-3.1-flash-lite` | Read 51 of 51 bills right on its own, typically in 2.8 s, and was the most available |
| 2 | `gemini-3.5-flash-lite` | Also 51 of 51 on its own, about as fast, but more often busy |
| 3 | `gemini-3.6-flash` | Larger model; its free daily allowance ran out after about 10 bills |
| 4 | `gemini-3.7-flash` | Most careful reader in a three-bill trial, but takes about 50 s a bill |

How it switches, without the person checking noticing:

- **A busy model is skipped at once.** If it says it's overloaded or over its limit, the next model is asked straight away, with no waiting and retrying.
- **A model over its per-minute limit comes back on Google's schedule.** Google says how long to wait ("retry in 7 s"), and the model is asked again as soon as that time is up. Otherwise it rests for 30 seconds.
- **A slow model gets company.** If there's no answer within 10 seconds, the next model is asked alongside, and the first answer is used.
- **A retired model is never asked again,** and a bad API key stops at once with a clear message.
- **Nothing is guessed.** If no model answers within two and a half minutes, the invoice is held for a person.

To use other models, set `GEMINI_MODELS` to a list, best first (for example `GEMINI_MODELS=gemini-3.6-flash,gemini-3.1-flash-lite`), or set `GEMINI_MODEL` to put one model first. `python scripts/compare_models.py <model> <model> …` tries models side by side on the same bills.

## Run it on your computer

You need Python 3.11 or newer and a Gemini API key (free from [Google AI Studio](https://aistudio.google.com/apikey)).

```
python -m venv .venv
.venv\Scripts\activate            (on Mac or Linux: source .venv/bin/activate)
pip install -r requirements.txt
```

Give it your key, either as an environment variable called `GEMINI_API_KEY` or in a file called `.env` in this folder (it's ignored by git):

```
GEMINI_API_KEY=your-key-here
```

Then start the app and open http://localhost:8000:

```
python start_app.py
```

New here? Click *Take the guided tour* on the first page. It walks through twelve of the example invoices, one problem at a time, in about three minutes.

`python start_app.py --mock` runs without a key, using the correct answers stored with the test data.

### From the command line

```
python check_invoices.py --all       # clear history, run all 13 invoices in order, print a score
python check_invoices.py invoices\01_apex_happy_intrastate.pdf
python check_invoices.py --reset     # clear history and records (the audit trail stays)
```

Add `--mock` to skip Gemini, `--fresh` to ignore saved readings, `-v` to see every check.

## Tests and scoring

```
pip install -r requirements-dev.txt
pytest
```

13 tests, offline, in about 3 seconds. They use the saved correct answers and a stand-in for Gemini, and cover:

- the examples getting the right answer whatever today's date is;
- saved held invoices counting against their order;
- one visitor's history staying separate from another's;
- the upload limit;
- model switching: busy, slow, retired, over the limit, all busy, bad key.

To measure the real thing, `python scripts/score.py --fresh` reads all 51 bills with Gemini (a few minutes) and reports:

- how many decisions it got right, and whether the reasons were right too;
- how well it read the examples' key fields;
- how long each read took (typical, 90th percentile and slowest);
- every Gemini call that failed, and why.

Without `--fresh` it uses saved readings where it has them. `python scripts/check_test_data.py` checks the test data itself (GSTIN check digits, totals, orders).

## Put it online

The repository includes `render.yaml`, so it deploys to [Render](https://render.com) as it is: *New → Blueprint*, pick this repository, and paste your Gemini key when asked. The key stays in Render's settings, never in the code.

- **Each visitor is kept separate.** Each visitor has their own history, records and uploads, kept apart by a cookie (turned on by `SEPARATE_VISITORS` in `render.yaml`). So one person clearing history or starting the guided tour doesn't wipe anyone else's.
- **Upload limits.** Each visitor can upload 20 files an hour, and the whole site 200, so nobody can use up the Gemini quota.
- **The free plan sleeps and forgets.** On Render's free plan the app sleeps after 15 minutes without visitors and takes up to a minute to wake. History and uploads start fresh after each restart. The 13 example invoices and their saved readings are part of the code, so they always work.
- **The launcher hides the wake-up.** `docs/index.html` is a small launcher page served free by GitHub Pages, which never sleeps. It opens instantly, explains the wait, wakes the server and opens BillClerk the moment it's ready. Share the launcher's address rather than the app's.

**Keeping it awake.** Render doesn't put a free service to sleep while it keeps getting visits, and one service running all month fits inside Render's 750 free hours. So a free uptime monitor that opens `https://billclerk.onrender.com/api/ping` every 10 minutes removes the wake-up wait. It doesn't stop history being forgotten when Render restarts or redeploys the app.

## The test data

There's no public dataset that links real invoices to purchase orders and a vendor list (companies keep that private), so the data here is built to follow real Indian GST rules. Every company is fictional. The GSTINs have real state codes and pass the official check-digit test, but belong to no one.

**The buyer** is RJ Garments Pvt Ltd, a garment maker in Tiruppur, Tamil Nadu. It buys from eight vendors, two of them small local shops without a GSTIN:

| Vendor | Where | Supplies |
|---|---|---|
| Apex Office Supplies | Chennai | toner, chairs, shredders |
| Bluewave IT Services | Bengaluru | IT support, cloud backup |
| Sahyadri Industrial Packaging | Pune | stretch wrap film |
| Coromandel Facility Services | Chennai | housekeeping, pest control |
| Konkan Tech Hardware | Mumbai | laptops, barcode scanners |
| Deccan Electricals | Hyderabad | blocked after failing a KYC check |
| Selvi Thread & Needle Store | Tiruppur | thread, needles, elastic; no GSTIN, hand-written bill book, paid by UPI |
| Kumaran Tailoring Supplies | Tiruppur | tailoring supplies; GST registration applied for |

**The thirteen invoices** come in three different layouts, like real vendors' invoices would. 05, 06 and 12 are scans with no selectable text, and 11 is a phone photo.

| # | What's going on | Result |
|---|---|---|
| 01 | Normal invoice, same state, so CGST + SGST | Pay |
| 02 | Normal invoice from another state, so IGST | Pay |
| 03 | First 240 of 400 rolls ordered | Pay |
| 04 | Another 176 rolls. Fine alone, but with 03 it's ₹1,04,000 billed on a ₹1,00,000 order | Hold |
| 05 | Invoice 01 sent again as a scanned reminder, number written `AOS-2627-42` instead of `AOS/26-27/0042` | Reject |
| 06 | Scan with no order number; BillClerk works out which order it belongs to | Pay, with a note |
| 07 | Right total, but IGST charged on a same-state supply, so the tax credit would be lost | Hold |
| 08 | Asks to be paid into a new bank account, the most common sign of invoice fraud | Hold |
| 09 | Blocked vendor, cancelled order | Reject |
| 10 | Perfect, but ₹6,46,640 is over the ₹5 lakh limit, so a manager signs off | Hold |
| 11 | A tilted, shadowed phone photo of a correct invoice | Pay |
| 12 | Extra ₹4,500 line and a new total added by hand with a pen | Hold |
| 13 | ₹290 over the order (0.3%), inside the tolerance | Pay, with a note |

Order matters for two of them: 05 is only a duplicate once 01 is saved, and 04 only goes over the order once 03 is saved. `check_invoices.py --all` and the guided tour both run them in the right order.

The invoices and test bills carry fixed dates from the end of October 2026, so BillClerk checks them as of 2 November 2026, when they were made. Otherwise they'd turn "more than a year old" one by one. Any other file is checked against today's date.

**Want to try more?** `test_bills/` has 38 more invoices it has never seen, one problem each: an unknown vendor, an invalid GSTIN, a bill made out to another company, a wrong total, GST at the wrong rate, a future date, a made-up order number, a quotation pretending to be an invoice, hand-written bills from small shops, GST charged without a GSTIN, a big cash bill, one purchase split into two bills, bill-book numbers that go backwards or start again in April, a second bill book, phone numbers that are a typo or completely different, an amount in words that doesn't match, a cash memo already paid at the counter, and more. Its README lists what each one should get.

## Assumptions

These are written into `data/rules.json` and shown on the app's Rules page.

- **Small differences are fine:** up to 1% of the order or ₹500, whichever is less, measured on the running total billed against the order.
- **Anything over ₹5,00,000 needs a manager.** Real companies set this in their approval matrix; it's a setting, not a law.
- **Invoices are matched to the purchase order only.** Matching against goods received (a "3-way match") is left out.
- **Every item is taxed at 18%,** to keep the test data simple.
- **An invoice number can't repeat within a financial year,** as GST rules require. That's what makes duplicates detectable.
- **Small suppliers without a GSTIN:** a business with turnover under ₹40 lakh (goods) or ₹20 lakh (services) doesn't have to register for GST, and an unregistered business can't charge it (CGST Act s.32). Their bills are paid without GST credit. If one adds GST anyway, the bill is held.
- **Purchases up to ₹6,000 don't need a purchase order.** It's a company setting in `rules.json`, kept low because small suppliers are paid without the GST checks. Bills from one supplier on the same day count together. A first bill from a supplier not on the list is held for the buyer to confirm if it's under this; above it, it's rejected like any unknown vendor.
- **A supplier without a GSTIN can bill up to ₹25,000 a month.** Also a setting in `rules.json`. Above it they should be set up like any other vendor, with purchase orders and bank details.
- **Over ₹10,000 must go by bank or UPI.** Cash payments above ₹10,000 a day to one person can't be claimed as a business expense under the income-tax rules on cash payments (old section 40A(3); India's new Income-tax Act took over in April 2026), so bills like that with no bank or UPI details are held. Bills from the same supplier on the same day are added up for this.
- **An order is only worked out automatically when BillClerk is at least 85% sure** and the next best match is clearly behind. Otherwise a person picks.

## What it doesn't do (yet)

Known limits, written down on purpose:

- **The AI can still misread a bill.** BillClerk is built so a misreading ends in a hold, not a wrong payment: the totals must add up, the GSTIN must pass its check digit, a hand-written date that looks impossible is read a second time, and a small shop's bill always needs the buyer's OK. A misreading can still give the wrong *reason* for a hold, and a type of bill nobody has tried yet may be read imperfectly.
- **Reading speed depends on Google.** Usually 2 to 3 seconds a bill. When every model is busy or over its free limit at once, it can take longer (up to two and a half minutes), and a bill it can't read in that time is held for a person.
- **No logins.** Anyone using the app can confirm a delivery or save to records under any name. A real deployment would tie each action to the person's own account. On the public site each browser has its own history, but clearing your cookies starts a new, empty one.
- **The free server sleeps and forgets.** It sleeps after about 15 minutes without visitors, and history and uploads start fresh after each restart (the 13 examples always work). Each visitor can upload 20 files an hour, and the whole site 200.
- **Matched against the order only.** No check against goods actually received (a "3-way match").
- **Simplified tax.** Every item is taxed at 18%. TDS on payments to job workers (stitching, embroidery) and composition-scheme suppliers aren't handled yet; both matter for a garment maker and would be next.
- **The limits are company settings I chose:** ₹6,000 without an order, ₹25,000 a month per small shop, ₹5,00,000 before a manager signs off. They live in `data/rules.json`. The ₹10,000 daily cash limit is the law.
- **Emails are drafts.** Nothing is sent; a person reviews and sends them.

## Versions

### BillClerk

| Version | Date | What changed |
|---|---|---|
| **2.0** | 19 Dec 2026 | Model switching with `gemini-3.1-flash-lite` as the default: typical read down from 15.8 s to 2.3 s, still 51/51 right. Fixes: each visitor kept separate on the public site; saved held invoices now count against their order (an order could otherwise be paid twice over); the upload limit can no longer be dodged with a made-up address; the examples no longer go stale a year after they were made. Added: dependencies pinned to exact versions, 13 offline tests, a scorer for all 51 bills, and a model comparison script. |
| 1.1 | 2 Nov 2026 | Leave a check while it runs; instant photo previews; faster PDF previews; the same style for every reason, with hover feedback and a focus outline for keyboard users. |
| 1.0 | 1 Nov 2026 | First version: the nine steps, the 13 examples, the guided tour, the audit trail, small-shop safeguards (buyer confirms, daily and monthly limits, bill-book numbers, phone check, UPI), a second look at hand-written dates, known limits written down on the Rules page, and the GitHub Pages launcher. |

The live site runs whatever was last deployed to Render.

### What it runs on

| | Version |
|---|---|
| Python | 3.12.7 on Render (`PYTHON_VERSION` in `render.yaml`); tested on 3.11, 3.12 and 3.14 |
| Reading models | `gemini-3.1-flash-lite`, then `gemini-3.5-flash-lite`, `gemini-3.6-flash`, `gemini-3.7-flash` |
| Gemini SDK | google-genai 3.12.0 |
| Web server | fastapi 0.168.3, uvicorn 0.58.0, python-multipart 0.0.37 |
| Reading PDFs | pdfplumber 0.11.11, pypdfium2 5.15.2 |
| Making the test invoices | reportlab 5.1.3, pillow 13.0.0 |
| Data and matching | pydantic 2.14.4, rapidfuzz 4.0.1, python-dotenv 1.2.4 |
| Records | SQLite (built into Python) |
| Tests | pytest 9.2.0, httpx 0.29.0 (`requirements-dev.txt`) |
| Hosting | Render free plan (app), GitHub Pages (launcher) |

Every dependency is pinned to an exact version in `requirements.txt`, so a deploy installs exactly what was tested.

## What's where

```
app/
  checks.py            the nine steps and every rule
  read_invoice.py      reads invoices with Gemini, and switches models when one is busy
  clean_values.py      tidies dates, amounts and invoice numbers so they can be compared
  gstin.py             GSTIN check-digit test
  emails.py            drafts emails to the vendor and the team
  records.py           records, history and the audit trail (SQLite), one set per visitor
  server.py            the web app's server
  static/index.html    the web page
docs/
  index.html           launcher page (GitHub Pages) that wakes the free server
  screenshots/         the pictures in this README
data/
  buyer.json, vendors.csv, purchase_orders.csv, purchase_order_lines.csv
  rules.json           tolerance, approval limit and the other settings
  correct_answers.json the right reading and decision for each example invoice
  saved_readings/      Gemini's readings, so a file is only read once
invoices/              the 13 example invoices
test_bills/            38 more invoices to upload yourself, one problem each
tests/                 the offline tests (pytest)
scripts/
  score.py             reads all 51 bills with Gemini and scores the results
  compare_models.py    tries several Gemini models on the same bills
  check_test_data.py   checks the test data itself
  make_*.py            make the test data and pre-draw invoice previews
check_invoices.py      runs invoices from the command line
start_app.py           starts the web app
render.yaml            how Render builds and runs the live site
```

To rebuild the test data: `python scripts/make_company_data.py`, then `python scripts/make_invoices.py` (needs `numpy` and Poppler's `pdftoppm` for the scans), then `python scripts/check_test_data.py` to check it. Rebuilding with unchanged data gives byte-identical files, so their saved readings stay valid.
