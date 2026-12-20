# verify/: checking products.json against the real world

Run the steps in this order. Each step is resumable and caches its work in `verify/data/`, which is not committed. Only the outputs listed below are committed.

```bash
python3 verify/static_checks.py          # 1. rule checks, no network (seconds)  -> verify/out/static_issues.csv
python3 verify/fetch.py --exclude bigbasket   # 2. open every listing URL in real Chrome -> verify/data/listings.jsonl (~1 h)
python3 verify/bb_slug_check.py          # 2b. BigBasket blocks page loads; its URL slug still names the product -> out/bb_slug_issues.csv
python3 verify/labels.py collect         # 3a. find label images (BigBasket image CDN + fetched galleries), ~25 min
python3 verify/labels.py ocr             # 3b. OCR them (macOS Vision), ~40 min for 12k images
python3 verify/labels.py match           # 3c. compare label numbers with ours   -> verify/data/label_match.json
python3 verify/labels.py batches         # 3d. write review batches of OCR mismatches -> verify/data/review/batchNN.json
#    agents read each batch's label images themselves and write data/review/resultNN.json (prompt below)
#    products with no label image at all: agents search the web -> data/review/webresultN.json
python3 verify/reconcile.py              # 4. ledger + issues + recheck list (dry run)
python3 verify/reconcile.py --apply      # 5. apply high-confidence fixes to products.json, recompute scores, append to fixes_log.csv
python3 verify/static_checks.py --strict # 6. must show no new errors before committing
```

**Outputs to read**

| File | What it is |
|---|---|
| `ledger.json` | Per product, every listing checked: URL, date, method, live price, MRP, stock, variant and trust score. Also how the nutrition was verified: label image URL and method (`ocr-auto`, `vision-agent`, `page-text`). This is the starting point for the next check. |
| `fixes_log.csv` | Permanent history of every change `--apply` made, with date, old value, new value, source and likely cause. |
| `issues.csv` | Every problem still open after the latest run (fixed ones move to `fixes_log.csv`), with the action: `fixed`, `removed offer`, `removed link`, `recheck`, or `none: label itself prints these numbers`. |
| `recheck.csv` | The short list that still needs a person or a second source. |
| `wrong_links.json` | Links proven to be another product. `reconcile.py` removes them every run, so they don't come back. |
| `REPORT-2026-12-20.md` | Summary of the first full check: what was wrong, why, what was fixed and what is open. |
| `CHECKLIST.md` | Rules for adding or editing a product, so the same mistakes are not repeated. |
| `SOURCES.md` | How each shop's page is read, which shops block automation, the BigBasket image-CDN pattern, and the checks that stop a wrong automatic fix. |

**What gets fixed automatically and what goes to `recheck.csv`**

- **Price.** Updated when all of these hold:
  - the live page is in stock;
  - the brand and product words match;
  - the flavour matches;
  - the pack size matches;
  - the change is under 60%;
  - the price is not under 50% of MRP.

  Otherwise the row goes to recheck.
- **Dead (404) links and wrong-flavour listings** are removed.
- **Out-of-stock offers** are dropped when the product has another in-stock offer. Otherwise they are kept, with low trust.
- **Nutrition.** Replaced only when an agent read the label for this exact product and flavour and marked the read `confident`. Values that are uncertain, from another flavour's label or unreadable go to recheck.

**Prompt used for label-review agents:** see `CHECKLIST.md` (Nutrition) for the rules. The agent gets a batch file with our values and the label image paths. It must:
1. open the image;
2. confirm the brand and flavour;
3. read the values per 100 g;
4. return `verdict` (`ok`, `wrong`, `label_is_other_product` or `unreadable`) with `label_per100`, `label_serving_g`, `confident`, `cause` and `image`.

On 2026-12-20, 20 random products that OCR had marked "match" were re-read this way, and all 20 were correct.

**Re-verifying later:** `python3 verify/fetch.py --max-age 168` refetches only listings older than 7 days.
To check one product, run `fetch.py --ids a123`, then `labels.py collect/ocr/match`, then `reconcile.py`.

**Requirements:** Python 3.9+, `pip install playwright ocrmac requests pillow`, Google Chrome installed, and macOS for the OCR step.

`lib.py` holds the derived-field formulas. `lib.recompute()` reproduces the live `ppu`, `c10`, `dens`, `prem` and `sc`
for all products, so always call it after editing raw values.
