"""Fetch every listing URL in products.json with real Google Chrome and record price, MRP, stock,
pack/variant text, gallery images and any nutrition text.

    python3 verify/fetch.py                 # all listing URLs not fetched in the last 3 days
    python3 verify/fetch.py --only bigbasket --limit 20 --workers 3
    python3 verify/fetch.py --ids a1,a2     # just these products
    python3 verify/fetch.py --max-age 0     # refetch everything

Needs: pip install playwright && Google Chrome installed (channel='chrome').
Why Chrome: BigBasket (Akamai) and Shopify stores refuse Playwright's bundled Chromium and plain
HTTP clients from this network, but load normally in real Chrome at a human pace.

Output: verify/data/listings.jsonl (one JSON object per URL fetch; newest line per URL wins)
        verify/data/shots/<hash>.png  (viewport screenshot, local only, not committed)
"""
import argparse, asyncio, hashlib, json, os, re, sys, time
from datetime import datetime, timezone
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib

DATA = os.path.join(lib.ROOT, 'verify', 'data')
LISTINGS = os.path.join(DATA, 'listings.jsonl')
SHOTS = os.path.join(DATA, 'shots')

HOST_GAP = {'bigbasket.com': float(os.environ.get('BB_GAP', 60)), 'zepto': 4, 'flipkart': 5, 'amazon.': 6, 'swiggy': 6}
SKIP_HOSTS = ('pricehistory', 'quickcommercedata', 'desertcart', 'indiamart', 'gulfood')

EXTRACT_JS = r"""
async () => {
  const out = {method: [], images: []};
  const T = document.body ? document.body.innerText : '';
  out.text_head = T.slice(0, 3500);
  const ni = T.search(/nutrition(al)? (information|facts|value)/i); out.nutrition_page_text = ni >= 0 ? T.slice(ni, ni + 1500) : null;
  out.title = document.title;
  const H = location.hostname;
  const num = v => { if (v == null) return null; const n = parseFloat(String(v).replace(/[^0-9.]/g, '')); return isNaN(n) ? null : n; };
  const addImg = u => { if (u && !out.images.includes(u) && out.images.length < 16) out.images.push(u); };

  // ---- BigBasket: __NEXT_DATA__ ----
  if (H.includes('bigbasket.com')) {
    try {
      const nd = JSON.parse(document.getElementById('__NEXT_DATA__').textContent);
      const pd = nd.props.pageProps.productDetails;
      const c = (pd.children || [])[0] || pd;
      const disc = (c.pricing || {}).discount || {};
      out.price = num((disc.prim_price || {}).sp); out.mrp = num(disc.mrp);
      const av = c.availability || {};
      out.in_stock = av.avail_status === '001' && !av.not_for_sale;
      out.stock_text = av.avail_status + (av.label ? ' ' + av.label : '');
      out.variant = [c.desc, c.w, c.pack_desc].filter(Boolean).join(' | ');
      out.brand = (c.brand || {}).name;
      (c.images || []).forEach(i => addImg(i.xxl || i.xl || i.l));
      out.nutrition_text = (c.tabs || []).map(t => t.title + ': ' + t.content.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ')).join('\n').slice(0, 6000);
      out.method.push('bb_next');
      out.city = (((nd.props || {}).pageProps || {}).city || null);
    } catch (e) { out.err_bb = String(e).slice(0, 200); }
  }

  // ---- Shopify: /products/<handle>.js from the page's own origin ----
  if (!out.price && (window.Shopify || document.querySelector('link[href*="cdn.shopify"],script[src*="cdn.shopify"]') || /\/cdn\/shop\//.test(document.documentElement.innerHTML.slice(0, 200000)))) {
    const m = location.pathname.match(/\/products\/([^/?#]+)/);
    if (m) {
      try {
        const r = await fetch('/products/' + m[1] + '.js', {credentials: 'same-origin'});
        if (r.ok) {
          const p = await r.json();
          const vid = new URLSearchParams(location.search).get('variant');
          out.variants = p.variants.map(v => ({id: v.id, title: v.title, price: v.price / 100, mrp: v.compare_at_price ? v.compare_at_price / 100 : null, available: v.available, grams: v.weight}));
          let v = p.variants.find(v => String(v.id) === vid) || p.variants[0];
          out.price = v.price / 100; out.mrp = v.compare_at_price ? v.compare_at_price / 100 : null; out.in_stock = !!v.available;
          out.variant = p.title + (v.title && v.title !== 'Default Title' ? ' | ' + v.title : '');
          (p.images || []).forEach(u => addImg(u.startsWith('//') ? 'https:' + u : u));
          out.nutrition_text = (p.description || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').slice(0, 6000);
          out.method.push('shopify_js');
        } else out.err_shopify = r.status;
      } catch (e) { out.err_shopify = String(e).slice(0, 200); }
    }
  }

  // ---- Amazon: buy-box price, M.R.P., availability, net quantity, hi-res gallery ----
  if (/amazon\./.test(H) && document.getElementById('productTitle')) {
    const q = s => document.querySelector(s);
    const off = s => { const e = q(s); return e ? num(e.textContent) : null; };
    out.variant = (q('#productTitle') || {}).textContent.trim();
    const first = sels => { for (const x of sels) { const v = off(x); if (v) return v; } return null; };
    out.price = first(['#corePriceDisplay_desktop_feature_div .priceToPay .a-offscreen', '#tp_price_block_total_price_ww .a-offscreen',
                       '#corePrice_feature_div .a-price:not(.a-text-price) .a-offscreen', '#apex_desktop .a-price:not(.a-text-price) .a-offscreen',
                       '#corePrice_desktop .a-price:not(.a-text-price) .a-offscreen']);
    out.mrp = first(['#corePriceDisplay_desktop_feature_div .basisPrice .a-offscreen', '#apex_desktop .basisPrice .a-offscreen',
                     '#corePrice_feature_div .a-text-price .a-offscreen', '#corePrice_desktop .a-text-price .a-offscreen']);
    if (out.mrp != null && out.price != null && out.mrp < out.price) out.mrp = null;  // a per-unit M.R.P., not the pack's
    const av = ((q('#availability') || {}).textContent || '').trim();
    out.stock_text = av.slice(0, 80);
    out.in_stock = out.price != null && !/unavailable|out of stock/i.test(av) && !q('#outOfStock');
    const det = [...document.querySelectorAll('#detailBullets_feature_div li, #productDetails_techSpec_section_1 tr, #productDetails_detailBullets_sections1 tr, #prodDetails tr')].map(e => e.innerText.replace(/\s+/g, ' ').trim());
    const nq = det.find(t => /^(Net Quantity|Item Weight|Net Content)/i.test(t));
    out.net_qty_text = nq || null;
    out.details = det.slice(0, 30).join(' || ').slice(0, 2500);
    out.bullets = [...document.querySelectorAll('#feature-bullets li')].map(e => e.innerText.trim()).join(' || ').slice(0, 2500);
    const html = document.documentElement.innerHTML, ci = html.indexOf("'colorImages'");
    if (ci >= 0) (html.slice(ci, ci + 20000).match(/"hiRes":"https:[^"]+"/g) || []).forEach(m => addImg(m.slice(9, -1)));
    out.seller = ((q('#sellerProfileTriggerId') || q('#merchant-info') || {}).textContent || '').trim().slice(0, 80);
    out.method.push('amazon');
  }

  // ---- JSON-LD Product ----
  const lds = [...document.querySelectorAll('script[type="application/ld+json"]')];
  for (const s of lds) {
    let j; try { j = JSON.parse(s.textContent); } catch (e) { continue; }
    const items = [].concat(j, (j['@graph'] || []));
    for (const it of items.flat()) {
      if (!it || !/Product/i.test(String(it['@type']))) continue;
      let offs = it.offers; if (!offs) continue;
      offs = [].concat(offs.offers || offs);
      const o = offs[0] || {};
      const pr = num(o.price ?? o.lowPrice);
      if (out.price == null && pr) { out.price = pr; out.method.push('jsonld'); }
      if (out.in_stock == null && o.availability) out.in_stock = /InStock|LimitedAvailability|PreOrder/i.test(o.availability);
      if (!out.variant && it.name) out.variant = it.name;
      [].concat(it.image || []).forEach(u => addImg(typeof u === 'string' ? u : u.url));
    }
  }
  // ---- meta tags ----
  const meta = k => (document.querySelector(`meta[property="${k}"],meta[name="${k}"],meta[itemprop="${k}"]`) || {}).content;
  if (out.price == null) { const p = num(meta('product:price:amount') || meta('og:price:amount') || meta('price')); if (p) { out.price = p; out.method.push('meta'); } }
  if (out.in_stock == null) { const a = meta('product:availability') || meta('availability'); if (a) out.in_stock = !/out|sold/i.test(a); }
  addImg(meta('og:image'));

  // ---- stock words in the visible page (only the top of the page, to avoid recommendation tiles) ----
  const top = T.slice(0, 2500);
  const oos = top.match(/out of stock|sold out|currently unavailable|notify me|coming soon|not available at|unavailable/i);
  out.oos_words = oos ? oos[0] : null;
  if (out.in_stock == null && oos) out.in_stock = false;

  // ---- big images on the page (gallery) ----
  [...document.images].filter(i => i.naturalWidth >= 450 && i.naturalHeight >= 300).forEach(i => addImg(i.currentSrc || i.src));
  out.price_words = (top.match(/₹\s?[\d,]+(?:\.\d+)?/g) || []).slice(0, 10);
  out.mrp_words = (top.match(/MRP[^₹\d]{0,12}₹?\s?[\d,]+(?:\.\d+)?/ig) || []).slice(0, 4);
  return out;
}
"""


def listing_urls(d, only=None, ids=None):
    """url -> {platform, ids, kinds}"""
    urls = {}
    for x in d:
        if ids and x['id'] not in ids:
            continue
        for kind, arr in (('offer', x.get('offs') or []), ('link', [w for w in x.get('w') or [] if w.get('k') == 'link'])):
            for o in arr:
                u = o['url']
                host = urlparse(u).netloc.lower()
                if any(s in host for s in SKIP_HOSTS):
                    continue
                key = u
                e = urls.setdefault(key, {'url': u, 'platform': o['p'], 'host': host, 'ids': [], 'kinds': set()})
                if x['id'] not in e['ids']:
                    e['ids'].append(x['id'])
                e['kinds'].add(kind)
    out = list(urls.values())
    if only:
        out = [e for e in out if only.lower() in (e['platform'] + ' ' + e['host']).lower()]
    return out


def done_recently(max_age_h):
    seen = {}
    if os.path.exists(LISTINGS):
        for line in open(LISTINGS):
            try:
                r = json.loads(line)
            except Exception:
                continue
            seen[r['url']] = r
    cutoff = time.time() - max_age_h * 3600
    return {u for u, r in seen.items() if r.get('ts', 0) >= cutoff and r.get('status') not in ('error', 'blocked')}


async def worker(name, ctx, queue, host_last, lock_w, args):
    from playwright.async_api import TimeoutError as PWTimeout
    page = await ctx.new_page()
    while True:
        try:
            e = queue.get_nowait()
        except asyncio.QueueEmpty:
            break
        host = e['host']
        # polite: at least args.gap seconds between two loads of the same host
        import random
        gap = next((g for k, g in HOST_GAP.items() if k in host), args.gap) * random.uniform(0.85, 1.4)
        while True:
            wait = host_last.get(host, 0) + gap - time.time()
            if wait <= 0:
                host_last[host] = time.time()
                break
            await asyncio.sleep(min(wait, 1.0))
        rec = {'url': e['url'], 'platform': e['platform'], 'host': host, 'ids': e['ids'], 'kinds': sorted(e['kinds']),
               'ts': time.time(), 'fetched_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), 'browser': 'chrome'}
        try:
            resp = await page.goto(e['url'], timeout=45000, wait_until='domcontentloaded')
            rec['http'] = resp.status if resp else None
            await page.wait_for_timeout(args.settle)
            try:
                await page.wait_for_load_state('networkidle', timeout=6000)
            except PWTimeout:
                pass
            rec['final_url'] = page.url
            info = await page.evaluate(EXTRACT_JS)
            rec.update(info)
            if rec.get('http') == 403 and 'Access Denied' in (info.get('text_head') or ''):
                rec['status'] = 'blocked'
            else:
              rec['status'] = 'ok' if rec.get('price') is not None else ('blocked' if (rec.get('http') or 0) in (401, 403, 429, 503) or re.search(r'just a moment|verify your browser|access denied|captcha', info.get('title') or '', re.I) else 'not_found' if (rec.get('http') or 0) >= 400 or re.search(r"page not found|404|doesn.t exist|no longer available|not a functioning page|domain is registered", (info.get('title') or '') + info.get('text_head', '')[:400], re.I) else 'no_price')
            if rec['status'] != 'ok' or args.shots:
                h = hashlib.md5(e['url'].encode()).hexdigest()[:16]
                p = os.path.join(SHOTS, h + '.png')
                await page.screenshot(path=p)
                rec['shot'] = os.path.relpath(p, lib.ROOT)
        except Exception as ex:
            rec['status'] = 'error'
            rec['error'] = str(ex)[:300]
        rec['method'] = '+'.join(rec.get('method') or []) if isinstance(rec.get('method'), list) else rec.get('method')
        async with lock_w:
            with open(LISTINGS, 'a') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        print(f"[{name}] {rec['status']:9s} {e['platform'][:10]:10s} pr={rec.get('price')} mrp={rec.get('mrp')} stock={rec.get('in_stock')} {e['ids'][:3]} {e['url'][:80]}", flush=True)
    await page.close()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only'); ap.add_argument('--ids'); ap.add_argument('--limit', type=int)
    ap.add_argument('--workers', type=int, default=4); ap.add_argument('--gap', type=float, default=3.0)
    ap.add_argument('--settle', type=int, default=2500); ap.add_argument('--max-age', type=float, default=72)
    ap.add_argument('--shots', action='store_true'); ap.add_argument('--profile', default='chrome-profile'); ap.add_argument('--exclude'); ap.add_argument('--headless', action='store_true')
    ap.add_argument('--urls', help='JSON file [{url, platform, ids}] to fetch instead of the catalogue links (e.g. new products)')
    args = ap.parse_args()
    os.makedirs(SHOTS, exist_ok=True)
    d = lib.load()
    ids = set(args.ids.split(',')) if args.ids else None
    if args.urls:
        todo = [{'url': e['url'], 'platform': e.get('platform') or '', 'host': urlparse(e['url']).netloc.lower(), 'ids': e.get('ids') or [],
                 'kinds': {'new'}} for e in json.load(open(args.urls))]
    else:
        todo = listing_urls(d, args.only, ids)
    recent = done_recently(args.max_age) if args.max_age > 0 else set()
    todo = [e for e in todo if e['url'] not in recent]
    if args.exclude:
        todo = [e for e in todo if args.exclude.lower() not in (e['platform'] + ' ' + e['host']).lower()]
    # interleave hosts so workers rarely wait on the per-host gap
    from collections import defaultdict
    byhost = defaultdict(list)
    for e in todo:
        byhost[e['host']].append(e)
    order = []
    while any(byhost.values()):
        for h in list(byhost):
            if byhost[h]:
                order.append(byhost[h].pop(0))
    if args.limit:
        order = order[:args.limit]
    print('to fetch:', len(order), flush=True)
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        prof = os.path.join(DATA, args.profile)
        ctx = await p.chromium.launch_persistent_context(prof, headless=args.headless, channel='chrome',
                                                         viewport={'width': 1280, 'height': 900}, locale='en-IN', timezone_id='Asia/Kolkata')
        q = asyncio.Queue()
        for e in order:
            q.put_nowait(e)
        host_last, lock_w = {}, asyncio.Lock()
        await asyncio.gather(*[worker(f'w{i}', ctx, q, host_last, lock_w, args) for i in range(args.workers)])
        await ctx.close()


if __name__ == '__main__':
    asyncio.run(main())
