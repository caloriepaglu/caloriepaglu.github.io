# Where each fact comes from, and how to re-check it

Every listing URL in `products.json` (`offs[].url` and `w[].url`) is re-fetched by `verify/fetch.py`.
It opens the page in real Google Chrome (`channel='chrome'`), waits for it to settle, and records
what it finds in `verify/data/listings.jsonl`: one line per fetch, with the newest usable line per URL winning.
`verify/ledger.json` keeps, for every product, which URL was checked, when, how, what it said, and the trust score.

## Shop by shop

| Shop | How the page is read | Price | MRP | Stock | Notes |
|---|---|---|---|---|---|
| **Brand sites on Shopify**: chaseprotein, thewholetruthfoods, myfitness, maxprotein, alpino, yogabars, superyou, notrocketscience, flexcookie, dokifoods, getmymettle, eatanytime, pintola and most others | `fetch('/products/<handle>.js')` from inside the page | `variants[].price/100` | `compare_at_price/100` | `variants[].available` | One URL often sells several pack sizes. `reconcile.py` picks the variant whose grams or pack count equals our `sz`. Plain HTTP clients get **429** from Shopify on this network, but the same request from inside Chrome works. Product images in the `.js` include the label panel. |
| **BigBasket** | `__NEXT_DATA__ → props.pageProps.productDetails.children[0]` | `pricing.discount.prim_price.sp` | `pricing.discount.mrp` | `availability.avail_status == '001'` | **Akamai blocks automated Chrome after 1-3 pages** (`403 Access Denied`), even at 1 page/min. Prices could not be re-checked automatically on 2026-12-20, so they need a real person's browser (for example Claude in Chrome) or another shop. Label images **do** work, because the image CDN is not protected (see below). |
| **Zepto** | JSON-LD (name only) + visible text | `og:title` "Buy at ₹X" / first `₹` under the name | struck-through `₹` after the price | "Add to Cart" vs "Notify"/"Out of stock" | Price can vary by pincode. The fresh profile has no pincode set (shown as "Select Location"). **Pack size comes from `Net Qty: 450 ml` in the page text**, and the listing title often leaves the size out. **Nutrition is printed as text** in a "Nutrition Information" section (`Protein (g): 10.0, ...`), which `fetch.py` saves as `nutrition_page_text` and `labels.py match` parses like a label. Check the basis: it is sometimes per serve, not per 100 g. |
| **HealthKart / MuscleBlaze** | JSON-LD `offers` | `offers.price` | text `MRP : ₹` | `offers.availability` | `navKey=VRNT-…` selects the flavour, so check that it is the right one. Several of our links pointed at another flavour's navKey. |
| **Flipkart** | JSON-LD | `offers.price` | not reliable | "Notify Me" = out of stock | |
| **Instamart** (`instamart.in`, `swiggy.com/instamart`) | JSON-LD | `offers.price` | — | `offers.availability` | `swiggy.com` sometimes shows "We'll be back shortly" (counts as no data). |
| **Smytten, LBB, KindLife, 1mg, PharmEasy, Nutrabay, HyugaLife, Blinkit** | JSON-LD or `product:price:amount` meta | yes | sometimes | JSON-LD/meta | Many old 1mg and Nykaa product URLs now return 404. |
| **The Whole Truth** | `https://thewholetruthfoods.com/llmFeed.json`: name, pack ("Box of 5"), price and canonical URL for every product | `price` | — | — | Many of our TWT offers pointed at `/categories/protein-bars` or at the feed itself. `reconcile.py` looks the product up by name plus pack count (`sz / sv`) and replaces the URL with the product's own `canonical_url`. |
| **Amul shop, Avvatar, Britannia, Milky Mist, iD Fresh and other non-Shopify brand pages** | visible text only | often missing | — | — | Usually brand/info pages, not shop listings. Don't use them as a price source. |
| **News sites, price trackers** (`pricehistory.app`, `quickcommercedata.com`, `theprint.in` …) | — | — | — | — | **Not valid price sources.** `static_checks.py` flags them as errors. |

## Nutrition labels

`verify/labels.py`:
1. **Collect** candidate images for each product:
   - **BigBasket image CDN**, from the `/pd/<pid>/` number in our BigBasket link. No browser is needed:
     `https://www.bbassets.com/media/uploads/p/<size>/<pid>_<k>-x.jpg` is the main image, and
     `https://www.bbassets.com/media/uploads/p/<size>/<pid>-<N>_<k>-x.jpg` is gallery image N (2..9).
     - `<size>` is `s` (about 8 KB), `m`, `l`, `xl` (600 px, used for OCR) or `xxl`.
     - The text after `-` (the slug) is ignored.
     - `k` is a version, and **each gallery position has its own `k`**: for example `40183664_8`, `40183664-3_6`, `40183664-8_1`. Several versions can exist and the highest is the newest. `bb_gallery()` probes k = 1..9 per position on the small `s` size and keeps the highest one that answers.
     - It stops at the first position with no image, or when an image repeats the previous one's bytes (the CDN's placeholder).
     - The label panel is usually gallery image 2-5. A full scan of 646 BigBasket products takes about 25 minutes.
   - Images recorded by `fetch.py` for every other listing, such as Shopify product images and Zepto/HealthKart galleries.
2. **OCR** every candidate with the macOS Vision framework (`pip install ocrmac`, about 0.2 s per image). The cache is in `verify/data/ocr/`.
3. **Match**: an image counts as a label when it has nutrient rows (protein plus at least 2 others). For every nutrient row the
   numbers on it are compared with our per-100 value **and** our per-serving value (`n × sv / 100`).
   Protein and kcal must both match for an automatic pass.
4. Where OCR disagrees, an agent looks at the actual image and records the label's per-100 values in
   `verify/data/vision_review.json`, with a verdict of `ok`, `wrong` (and why) or `unreadable`.

## Trust scores (in `ledger.json`)

- **Price**
  - In stock, the live price matches or was updated, and the pack size is confirmed: 0.9-0.95.
  - Price more than 50% below MRP: at most 0.6, and the row is on `recheck.csv` to confirm on a second shop.
  - Out of stock: 0.35. The price shown on an unavailable listing is not trusted. When the product has an in-stock offer, the out-of-stock one is dropped.
  - Page gone (404): 0. The offer is removed.
  - Blocked (BigBasket): 0.4, unverified.
- **Nutrition**
  - Label image read and matching: 0.9-0.95.
  - Label differs and was corrected from the image: 0.9.
  - No label image found: 0.5.
  - No nutrition on the site: 0.

## Checks that stop a wrong automatic fix

`reconcile.py` changes a price only when the live page is clearly the same product and pack:

- **Same product.** The brand must appear in the listing title, and at least half of the distinctive words of our name must appear on the page.
  - Ignored words: generic ones such as protein, high, bar, plain, and the brand itself.
  - Example: b170 "Lo! Foods Keto Almond Cookies" linked to a Zepto page for "Protein Chef Keto Almond Cookies". It went to recheck.
- **Same flavour.** The flavour words in the listing title or variant must match ours. If they don't, the offer is removed.
- **Same pack.** The live size must be one of our sizes.
  - Live size comes from Net Qty, the Shopify variant grams, or "N x M g" or "pack of N" in the title.
  - When the title shows a multipack such as "80 g x 2", only the total counts.
- **Size fix is safe.** A pack-size correction is applied only when:
  - it came from Net Qty and the page is in stock;
  - only one size was found;
  - the price per 100 g stays within 0.6-1.6× of ours. This stops "50 g bar" being read off a 12-pack page.
- **Price change is believable.**
  - A change of 60% or more goes to recheck.
  - So does a price under 50% of MRP: it is likely a time-limited deal, so confirm it on a second shop.
