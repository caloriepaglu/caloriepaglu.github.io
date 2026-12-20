# Before adding a product or changing its details

Each rule below comes from a real mistake found in the 2026-12-20 full check. The name in brackets is the
`static_checks.py` rule that catches it automatically. Run `python3 verify/static_checks.py --strict`
before committing; it exits non-zero on any error.

## Price listings (`offs`)
1. **Use the live shop page of this exact flavour and pack**, never a news article, press release, price tracker or
   data aggregator (`P0_price_from_news`, `P0_third_party_source`). Launch articles and trackers quote old or MRP prices.
2. **Pack size `sz` = the total grams/ml you get for `pr`.** For "Pack of 6 x 60 g" that is 360, not 60 (`P3_size_vs_url`,
   `P4_offer_spread`). The Skyr 700 g error was a big-pack price stored against a small size.
3. **One Shopify URL often sells several pack sizes.** Store one offer per variant, and check the variant's own price, not the
   first one on the page.
4. **The link must be the same flavour** (`L1_flavour_vs_url`). HealthKart/MuscleBlaze `navKey` and Shopify `?variant=`
   select the flavour, so open the link and check the flavour name on the page.
5. **Only in-stock listings.** An out-of-stock listing may show an old or placeholder price. If the only listing is out of
   stock, still add it, but put it on `recheck.csv`.
6. **Price more than 50% below MRP**: treat it as a limited-time offer and confirm on a second shop before using it (`P2_deep_discount`).
7. **MRP must not be below the price** (`P1_price_gt_mrp`).
8. **The listing must be this product, from this brand.** Search results on quick-commerce apps return look-alikes:
   for example "Lo! Foods Keto Almond Cookies" was linked to a Protein Chef product. Check that the brand and the product
   words are in the listing title. `reconcile.py` flags this as "listing may be a different product".
9. **Link to the product page, not a category page or the brand's data feed.** 62 The Whole Truth offers pointed at
   `/categories/protein-bars` or `/llmFeed.json`. Category grids show one pack size, often not ours.
10. **Zepto/Blinkit/Instamart titles often leave out the size.** Read the "Net Qty" line on the page for `sz`.
11. **When a price goes up, re-read the MRP too.** A stale MRP below the new price is an error (`P1`).
12. Record where it came from. After adding, run `python3 verify/fetch.py --ids <id>` and `python3 verify/reconcile.py`
   so the ledger has the source, date, stock and method.

## Nutrition (`n`, `sv`)
1. **Read the label image of this exact flavour and pack**, not the brand's generic description text and not a sister
   flavour's panel. Note the image URL.
2. **Store per 100 g (or 100 ml).** If the label only gives per serving, divide by the serving size printed **on the label**.
   Never derive values from a front-of-pack claim. For example, "25 g protein" / 150 g pack only works when the
   label says so.
3. **Check calories:** 4×protein + 4×carbs + 9×fat should be within about 15% of kcal (`N1_atwater`). When it isn't, the usual reason is
   sugar alcohols (polyols) or fibre listed inside carbs. That is fine if the label says so; otherwise re-read.
4. **Sanity checks:** sugar ≤ carbs, added sugar ≤ sugar, saturated fat ≤ fat, protein+carbs+fat ≤ 100 g per 100 g
   (`N2_mass`, `N3_*`).
5. **Serving size `sv`** must be the label's serving (one bar, one cup), so that per-serving numbers on the site are right.
   A name claim like "20g Protein" should equal `n.pro × sv / 100` (`N6_claim`).
6. If no readable label exists, leave `ok:false` rather than estimating.
7. **Sister products are the biggest source of nutrition errors.** In the full check, the most common cause was values copied
   from a related product. Examples:
   - Pintola's whey, plant-protein and organic peanut butters each carried another's numbers.
   - Godrej Jersey Full Cream and Toned milk had each other's values.
   - Hookd's two chip flavours shared one set of values.
   - Health On Plants tofus shared a mistyped kcal and sugar.

   Read each SKU's own panel, even when the brand's range looks the same.
8. **Watch for old recipes.** Epigamia, Get-A-Whey, Yoga Bar, True Elements and Milky Mist products had values from an older pack.
   When a shop shows two different panels, use the newest pack (check the date or "new" on the pack) and note it.
9. **Read the right column.** Common slips:
   - the %RDA column taken as grams (Modern Bakers' fat);
   - saturated fat taken as total fat (Sattviko);
   - carbs copied into sugar (Treet);
   - per-serving values entered as per-100;
   - kJ entered as kcal.
10. **Never put 0 for a nutrient the label doesn't print.** Leave it out. A guessed fibre of 22 g on a lassi was one example.
11. **A shop's photo gallery can include another flavour's label**, because quick-commerce galleries reuse images across variants. If
    the panel itself doesn't name the flavour, check that it came from this flavour's own listing.

## After any edit
- Derived fields (`ppu`, `c10`, `dens`, `prem`, `sc`) must be recomputed with `lib.recompute()`.
  Never edit them by hand. `static_checks.py` reports any drift.
