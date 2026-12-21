# SOP: checking a product before it goes live, and re-checking live products

Applies to every new product and every change to a live one. It also runs on the whole catalogue, at least weekly.
`CHECKLIST.md` has the rules with the real mistakes behind them. `README.md` has the scripts. This file says what must
be true before a product is shown and who checks it.

## 1. What counts as evidence

| Source | Counts for | Notes |
|---|---|---|
| A shop's live product page loaded by `fetch.py` (Blinkit, Zepto, Instamart, Amazon, Flipkart, HealthKart, 1mg, brand site …) | price, MRP, pack size, stock, title, photos | Must be the product page of this flavour and pack, loaded in the last 7 days |
| The pack photo (front/back) | nutrition, serving size, net quantity, MRP printed on pack | Must be this flavour's own listing or the brand's own page |
| The brand's own product page | MRP, pack size, nutrition | A second source for D2C brands sold in one shop only |

**Never evidence:** search-result cards (leads only), price trackers, news or launch articles, aggregators, AI summaries,
a sister flavour's page, a BigBasket page we could not load.

## 2. The checks

Each check gives **pass**, **fail** or **unknown**. The ids are used in `fixes_log.csv` and in the product's ledger entry.

**Identity: is this listing our product?**
- I1. The brand opens the listing title.
- I2. The product words of our name are on the listing (≥ 85 %).
- I3. The flavour matches: no flavour word extra or missing.
- I4. The listing's pack size equals our `sz` (title, "Net Qty" or the variant's own size).
- I5. The photo shows the same pack (checked by eye or agent for new products and on any doubt).
- I6. Not a combo, assorted or "pack of N flavours" listing.

**Price**
- P1. The live page loaded in the last 7 days and the item is in stock.
- P2. Price ≤ MRP.
- P3. The discount is ≤ 50 %, or a second shop shows the same price.
- P4. The same pack has the same MRP on every source (±5 %).
- P5. Price per 100 g and MRP per 100 g are within 1/3–3× of similar products, and 0.4–2.5× of the brand's
  other products in the category (`audit.py` A1–A3). Real exceptions are listed in `data/fill/price_ok.json`, with a reason.
- P6. **Two sources agree on pack size and MRP**: two shops, or a shop plus the brand site, or a shop plus the pack photo.

**Nutrition**
- N1. Read from the nutrition panel of this flavour (not a sister flavour, not marketing text).
- N2. Calories ≈ 4×protein + 4×carbs + 9×fat (±15 %, unless polyols or fibre explain it).
- N3. Sugar ≤ carbs, added sugar ≤ sugar, sat fat ≤ fat, protein+carbs+fat ≤ 100 g.
- N4. The protein claim in the name equals protein × serving (or × pack).
- N5. A second read agrees: OCR and a vision agent, or a second listing's panel.
- N6. Not identical to another product's panel, unless the brand prints one table for all flavours (`data/fill/accepted.json`).

**Our own data**
- D1. Derived fields come from `lib.recompute()`, never typed by hand.
- D2. Tags match the ingredients (vegan, sugar-free, no added sugar, gluten-free).
- D3. Unit, form and ready/cook follow the conventions (drinks in ml, paneer = cook, seeds and muesli = ready).
- D4. Not a duplicate of another record.

## 3. The gate: what goes live

- **Critical checks:** I1–I4, I6, P1, P2, P4, P5, N1–N3. If any of them fails, the offer is removed, or the product is held
  (`ok:false`, not shown). Nothing goes live on an "unknown" critical check.
- **Verified** = every critical check passes **and** P6 passes with two independent sources.
- **Verified, 1 shop** = every critical check passes, and the only shop is backed by the brand site or the pack photo.
  It goes live and is re-checked first in the next run.
- **Held** = anything else. Held products wait in `recheck.csv` with the failing check, for the next run or a person.

## 4. Two independent checkers

| | Checker A: pipeline | Checker B: blind agent |
|---|---|---|
| Gets | our record and the fetched pages | only brand + name + flavour, **not our numbers** |
| Does | runs the checks above with scripts, OCR and label-reading agents | finds the product on shops itself, reads pack size, MRP, price, protein and kcal per 100 g from the pages and photos |
| Catches | rule breaks, mismatches between sources | mistakes the pipeline repeats consistently (wrong pack chosen, sister flavour, wrong page) |

- B runs on: every new product; every product where A changed price, size or nutrition; and a random 5 % of products A
  passed, to measure A's miss rate.
- When A and B disagree, the product is held until a third look at both sets of evidence settles it. The cause goes in
  `fixes_log.csv`.

## 5. Database sweeps

`python3 verify/audit.py` compares each product with its category, its brand's other products and its own offers:
outliers, wrong packs, MRP disagreements, copied labels, tag errors, duplicates. Run it after every data change, alongside
`static_checks.py --strict`.
- No **error** row may be committed.
- Each **warn** row is resolved (fixed, or marked as fine in `price_ok.json` / `accepted.json` with a reason) before a
  release, or left on `recheck.csv` with a reason.

## 6. Order of work (one product or the whole catalogue)

1. `search_urls.py` → `match_search.py`: find candidate listings on Blinkit, Zepto, Amazon and Flipkart.
2. `fetch.py`: load every candidate and existing listing (not BigBasket, which blocks automated browsers).
3. `labels.py collect/ocr/match`, plus label-reading agents on any mismatch.
4. `reconcile.py`: identity, price and nutrition checks per listing; writes `ledger.json`.
5. `audit.py` + `static_checks.py --strict`: catalogue-wide sweeps.
6. Checker B on the products required by section 4.
7. Apply fixes with `--apply` (logged in `fixes_log.csv`); held products go to `recheck.csv`.
8. Re-run step 5. Commit only when it shows zero errors.

## 7. Record keeping

- `ledger.json`: for every product, each source used (URL, date, method, live price, MRP, size, stock, check results)
  and how the nutrition was confirmed. Start from this the next time the product is checked.
- `fixes_log.csv`: every change, with the old value, the new value, the source and why the mistake happened.
- A BigBasket price is never "confirmed". BigBasket blocks automated browsers, so its offers stay only when another
  source confirms the same pack's MRP.
