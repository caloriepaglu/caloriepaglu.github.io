"""Compare live listing data + label reads with products.json; write the ledger, issues and recheck list;
optionally apply high-confidence fixes.

    python3 verify/reconcile.py            # dry run: writes verify/ledger.json, verify/issues.csv, verify/recheck.csv
    python3 verify/reconcile.py --apply    # also edits products.json (and recomputes derived fields)

Inputs: products.json, verify/data/listings.jsonl (fetch.py), verify/data/label_match.json (labels.py),
        verify/data/vision_review.json (agent label reads for OCR mismatches, optional),
        verify/out/static_issues.csv (static_checks.py)
"""
import csv, glob, json, os, re, sys, time
from urllib.parse import urlparse
from collections import Counter, defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib, static_checks

V = os.path.join(lib.ROOT, 'verify')
DATA = os.path.join(V, 'data')
TODAY = date.today().isoformat()


CHALLENGE = re.compile(r'just a moment|verify your browser|access denied|attention required|are you a robot|captcha|too many requests', re.I)


def classify(r):
    """A page is only 'not_found' (dead) on a real 404/410, or a 200 page that says it doesn't exist.
    403/429/503 and bot-check pages ('Just a moment...', 'Access Denied') mean we were blocked, not that the product is gone."""
    st, http, title = r.get('status'), r.get('http') or 0, r.get('title') or ''
    if st != 'not_found':
        return st
    if http in (404, 410):
        return 'not_found'
    if http in (401, 403, 429, 503) or CHALLENGE.search(title):
        return 'blocked'
    if http == 200 and re.search(r'404|not found|doesn.t exist|no longer available', title, re.I):
        return 'not_found'
    return 'blocked' if http >= 400 else 'no_price'


def latest():
    """newest usable record per URL (an 'ok' beats a later 'blocked'/'error')"""
    out = {}
    p = os.path.join(DATA, 'listings.jsonl')
    if not os.path.exists(p):
        return out
    rank = {'ok': 3, 'not_found': 2, 'no_price': 1, 'blocked': 0, 'error': 0}
    for line in open(p):
        try:
            r = json.loads(line)
        except Exception:
            continue
        r['status'] = classify(r)
        o = out.get(r['url'])
        if not o or rank.get(r['status'], 0) >= rank.get(o['status'], 0):
            out[r['url']] = r
    return out


def num(s):
    try:
        return float(str(s).replace(',', ''))
    except Exception:
        return None


def live_mrp(r):
    m = _live_mrp(r)
    # 1mg renders "MRP ₹390" and "10% off" back to back, read as ₹39010: split it when MRP less that % gives the price
    try:
        price = float(r.get('price'))
    except (TypeError, ValueError):
        price = None
    if m and price and m > 3 * price and float(m).is_integer():
        s = str(int(m))
        for k in (1, 2):
            if len(s) > k:
                base, pct = int(s[:-k]), int(s[-k:])
                if 0 < pct < 100 and abs(base * (1 - pct / 100) - price) <= max(2, 0.02 * price):
                    return float(base)
    return m


def _live_mrp(r):
    if r.get('mrp'):
        return float(r['mrp'])
    for w in r.get('mrp_words') or []:
        m = re.search(r'([\d,]+(?:\.\d+)?)\s*$', w.replace('\n', ' ').strip())
        if m:
            return num(m.group(1))
    # Zepto layout: "₹ / 81 / ₹85" right under the product name
    if 'zepto' in r.get('host', ''):
        m = re.search(r'₹\s*\n?\s*([\d,]+)\s*\n[\s\xa0]*\n?₹\s?([\d,]+)', r.get('text_head', ''))
        if m and num(m.group(2)) and num(m.group(2)) >= num(m.group(1)):
            return num(m.group(2))
    return None


WORDNUM = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'twelve': 12, 'fifteen': 15, 'twenty': 20, 'thirty': 30}
PACK_RE = re.compile(r'(?:pack\s*of|combo\s*of|set\s*of|box\s*of)\s*(\d+)|(\d+)\s*(?:x|\*|×)\s*(\d+(?:\.\d+)?)\s*(g|gm|ml)\b|\(?(\d+(?:\.\d+)?)\s*(g|ml)\s*(?:x|\*|×)\s*(\d+)\)?|(\d+)\s*(?:pcs|pieces|bars|units|packs|sachets|cups|bottles|cans|n)\b', re.I)


NETQ = re.compile(r'(?:net\s*qty|net\s*quantity|net\s*weight|net\s*wt\.?|pack\s*size|unit)\s*[:\-]?\s*(?:\d+\s*pack\s*)?\(?\s*(\d+(?:\.\d+)?\s*(?:kg|g|gm|ml|l|ltr)\b(?:\s*x\s*\d+)?)', re.I)


def page_net_qty(r):
    if r.get('net_qty_text'):  # Amazon product-details row, e.g. 'Net Quantity : 400.0 Grams'
        t = re.sub(r'\bkilo ?grams?\b', 'kg', r['net_qty_text'], flags=re.I)
        t = re.sub(r'\bgrams?\b', 'g', t, flags=re.I)
        t = re.sub(r'\bmilli ?litres?\b|\bmilliliters?\b', 'ml', t, flags=re.I)
        t = re.sub(r'(\d)\.0\b', r'\1', t)
        m = re.search(r'(\d+(?:\.\d+)?\s*(?:kg|g|ml|l)\b)', t, re.I)
        if m and not re.search(r'count|piece|unit', t, re.I):
            return m.group(1)
    if 'blinkit.com' in (r.get('url') or '') and r.get('variant'):  # Blinkit: the pack size is the line right under the title
        ls = [l.strip() for l in (r.get('text_head') or '').split('\n')]
        SZ = r'(\d+\s*x\s*)?\d+(\.\d+)?\s*(g|kg|ml|l)'
        if r.get('price') is not None:  # 'Select Unit' pages: the chosen unit is the size line right above '₹<price>' + 'MRP ₹..'
            pr = '₹' + ('%g' % r['price'])
            for i in range(len(ls) - 2):
                if re.fullmatch(SZ, ls[i], re.I) and ls[i + 1] == pr and ls[i + 2].startswith('MRP'):
                    return ls[i]
        for i, l in enumerate(ls[:-1]):
            if l == r['variant'].strip() and re.fullmatch(r'(\d+\s*x\s*)?\d+(\.\d+)?\s*(g|kg|ml|l)', ls[i + 1], re.I):
                return ls[i + 1]
    m = NETQ.search((r.get('text_head') or '')[:3500])
    return m.group(1) if m else ''


def pack_totals(text):
    """candidate total net quantities (g/ml) described by a listing title/variant"""
    t = (text or '').replace('\n', ' ')
    singles = lib.sizes_in(t)
    multi = [m for m in PACK_RE.finditer(t)]
    out = set() if any(m.group(2) or m.group(5) for m in multi) else set(singles)
    for m in PACK_RE.finditer(t):
        if m.group(2) and m.group(3):
            out.add(int(m.group(2)) * float(m.group(3)))
        elif m.group(5) and m.group(7):
            out.add(float(m.group(5)) * int(m.group(7)))
        else:
            k = int(m.group(1) or m.group(8) or 1)
            for s in singles:
                out.add(k * s)
    return sorted(out)


FLAV = set(lib.FLAVOURS) - {'milk', 'cream', 'mixed', 'natural', 'original', 'classic', 'dark', 'white', 'oats', 'butter',
                            'crunchy', 'smooth', 'creamy', 'plain', 'date', 'cookie', 'cookies', 'salt', 'protein'}


SYN = {'chilli': 'chili', 'berries': 'berry', 'strawberries': 'strawberry', 'blueberries': 'blueberry', 'cranberries': 'cranberry'}


def flavour_conflict(ours, live):
    a = {SYN.get(w, w) for w in lib.norm(ours).split()}
    b = {SYN.get(w, w) for w in lib.norm(live).split()}
    for s_ in (a, b):  # choco / chocolate / cocoa name one flavour
        if s_ & {'choco', 'chocolate', 'cocoa'}:
            s_ |= {'choco', 'chocolate', 'cocoa'}
    extra = sorted((b & FLAV) - a)
    missing = sorted((a & FLAV) - b)
    return extra, missing


TWT = None
WRONG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'wrong_links.json')))


def twt_lookup(x, o):
    """The Whole Truth publishes https://thewholetruthfoods.com/llmFeed.json (name, price, canonical_url per pack)."""
    global TWT
    if TWT is None:
        p = os.path.join(DATA, 'twt_feed.json')
        TWT = json.load(open(p))['products'] if os.path.exists(p) else []
    base = lib.norm(re.sub(r'\(.*?\)', '', x['nm']))
    k = round(o['sz'] / x['sv']) if x.get('sv') else None
    hits = []
    for p in TWT:
        nm = p['name'].split(' — ')[0]
        m = re.search(r'(?:box|pack)\s*of\s*(\d+)', p['name'], re.I)
        core = lib.norm(re.sub(r'\s*-\s*(?:box|pack)\s*of\s*\d+.*', '', nm, flags=re.I))
        if core == base and m and k and int(m.group(1)) == k:
            hits.append(p)
    return hits[0] if len(hits) == 1 else None


def check_offer(x, o, r):
    """returns dict(status, live_price, live_mrp, in_stock, size_ok, note, fix)"""
    res = {'url': o['url'], 'platform': o['p'], 'ours': {'pr': o['pr'], 'mrp': o.get('mrp'), 'sz': o['sz']}}
    if 'thewholetruthfoods.com' in o['url'] and '/products/' not in o['url']:
        t = twt_lookup(x, o)
        if t:
            price = float(t['price'])
            res.update(status='price_ok' if abs(price - o['pr']) <= max(2, 0.03 * o['pr']) else 'price_changed', live_price=price,
                       live_mrp=None, in_stock=None, size_ok=True, method='twt_llmFeed', live_title=t['name'],
                       new_url=t['canonical_url'], fetched_at=TODAY)
            return res
    if WRONG.get(o['url']) and x['id'] in WRONG[o['url']]['ids']:
        res.update(status='wrong_product_link', variant_flag=WRONG[o['url']]['why'], method='wrong_links.json')
        return res
    if 'bigbasket.com' in o['url'] and not (r and r.get('status') == 'ok'):
        import bb_slug_check
        sc = bb_slug_check.check(x, o['url'])
        if sc and sc['problems'] and (any('brand' in p or 'flavour' in p for p in sc['problems']) or sc['cover'] == 0):
            res.update(status='wrong_product_link', live_title=sc['slug'], method='bigbasket_url_slug', variant_flag='; '.join(sc['problems']))
            return res
    if not r:
        res['status'] = 'unverified_bigbasket_blocks_bots' if 'bigbasket.com' in o['url'] else 'not_fetched'
        res['note'] = 'BigBasket returns 403 to automated Chrome after 1-3 pages; re-check by hand or with Claude in Chrome' if 'bigbasket.com' in o['url'] else None
        return res
    res.update(fetched_at=r.get('fetched_at'), method=r.get('method'), http=r.get('http'))
    st = r['status']
    if st == 'not_found':
        res['status'] = 'dead_link'; return res
    if st in ('blocked', 'error'):
        res['status'] = 'unverified_' + st; return res
    if st == 'no_price':
        res['status'] = 'no_price_on_page'; res['in_stock'] = r.get('in_stock'); return res
    price, mrp, stock = float(r['price']), live_mrp(r), r.get('in_stock')
    vtext = ' '.join(filter(None, [r.get('variant'), r.get('title')]))
    if mrp is not None and mrp < price:
        mrp = None
    # Shopify: pick the variant whose size matches ours
    if r.get('variants') and len(r['variants']) > 1:
        best = None
        same_url = [oo['sz'] for oo in x.get('offs') or [] if oo['url'] == o['url']]
        bases = set(lib.sizes_in((r.get('variant') or '').split('|')[0] + ' ' + x['nm'] + ' ' + (r.get('title') or '')))
        if x.get('sv'):
            bases.add(x['sv'])
        if same_url:
            bases.add(min(same_url))
        # one Shopify page often sells every flavour: try variants of our flavour first, and skip other flavours
        ours_txt = x['nm'] + ' ' + (x.get('v') or '')
        def fl_rank(v):
            extra, missing = flavour_conflict(ours_txt, v.get('title') or '')
            return 2 if (extra and missing) else (0 if not missing else 1)
        cands = sorted(r['variants'], key=fl_rank)
        if any(fl_rank(v) == 0 for v in cands):
            cands = [v for v in cands if fl_rank(v) < 2]
        for v in cands:
            t = (v.get('title') or '').lower()
            if any(abs(tt - o['sz']) / o['sz'] < 0.06 for tt in pack_totals(t)):
                best = v; break
            ks = [int(n) for n in re.findall(r'\d+', t)] + [WORDNUM[w] for w in re.findall(r'[a-z]+', t) if w in WORDNUM]
            if re.search(r'single|default', t) or not ks:
                ks.append(1)
            if any(abs(k * b - o['sz']) / o['sz'] < 0.06 for k in ks for b in bases):
                best = v; break
        if best:
            price, mrp, stock = best['price'], best.get('mrp'), best.get('available')
            vtext = (r.get('variant') or '').split('|')[0] + ' | ' + best['title']
            res['variant_picked'] = best['title']
            if mrp is not None and mrp < price:
                mrp = None
        else:
            res['variant_ambiguous'] = [v['title'] for v in r['variants']][:8]
    nq = page_net_qty(r) if not r.get('variants') else ''
    tots = pack_totals(nq) if nq else pack_totals(vtext)
    res['size_evidence'] = 'net_qty' if nq else ('variant' if res.get('variant_picked') else 'title')
    size_ok = None if not tots else any(abs(t - o['sz']) / o['sz'] < 0.06 for t in tots)
    extra, missing = flavour_conflict(f"{x['b']} {x['nm']} {x.get('v') or ''}", vtext)
    res.update(live_price=price, live_mrp=mrp, in_stock=stock, live_title=vtext[:200], live_sizes=tots[:6], size_ok=size_ok,
               flavour_extra=extra, flavour_missing=missing)
    same = abs(price - o['pr']) <= max(2, 0.03 * o['pr'])
    if stock is False:
        res['status'] = 'out_of_stock'
    elif same:
        res['status'] = 'price_ok'
    else:
        res['status'] = 'price_changed'
    if extra and missing:
        res['variant_flag'] = f'live page is {extra}, ours is {missing}'
    stop = {'protein', 'high', 'with', 'and', 'the', 'of', 'g', 'gm', 'gms', 'grams', 'pack', 'bar', 'bars', 'no', 'added', 'sugar', 'free',
            'rich', 'in', 'for', 'x', 'plain', 'original', 'classic', 'regular', 'natural', 'premium', 'super', 'new'}
    stop |= set(lib.norm(x['b']).split())
    ours_t = [w for w in lib.norm(x['nm']).split() if w not in stop and not re.match(r'^\d', w) and len(w) > 2]
    live_t = set(lib.norm(vtext + ' ' + (r.get('text_head') or '')[:600]).split())
    if ours_t:
        cov = sum(1 for w in ours_t if w in live_t) / len(ours_t)
        res['name_cover'] = round(cov, 2)
        generic = {'foods', 'food', 'the', 'india', 'co', 'company', 'nutrition', 'naturals', 'organics', 'by', 'and'}
        btoks = [w for w in lib.norm(x['b']).split() if w not in generic] or lib.norm(x['b']).split()
        title_t = set(lib.norm(r.get('title') or vtext).split())
        brand_on_title = any(w in title_t for w in btoks) or lib.norm(x['b']).replace(' ', '') in lib.norm(r.get('title') or vtext).replace(' ', '')
        if not brand_on_title and r.get('platform') not in ('Brand site',):
            res['identity_flag'] = f"brand '{x['b']}' not in listing title"
        elif cov < 0.5 and len(ours_t) >= 2:
            res['identity_flag'] = f'only {cov:.0%} of our name words on the listing'
    return res


def trust_price(c):
    s = c['status']
    base = {'price_ok': 0.95, 'price_changed': 0.9, 'out_of_stock': 0.35, 'dead_link': 0.0, 'no_price_on_page': 0.3,
            'unverified_blocked': 0.4, 'unverified_error': 0.3, 'not_fetched': 0.4, 'unverified_bigbasket_blocks_bots': 0.5}.get(s, 0.3)
    if c.get('size_ok') is False:
        base = min(base, 0.4)
    if c.get('variant_flag'):
        base = min(base, 0.3)
    if c.get('live_mrp') and c.get('live_price') and c['live_price'] < 0.5 * c['live_mrp']:
        base = min(base, 0.6)
    return round(base, 2)


CAUSES = {
    'dead_link': 'listing removed or URL changed since it was added',
    'out_of_stock': 'stock ran out; price on an unavailable listing cannot be trusted',
    'price_changed': 'price moved since the product was added (or the price was read from the wrong pack/variant)',
    'size_mismatch': 'pack size stored differs from what the listing sells (multipack vs single unit)',
    'variant': 'link points at another flavour/variant of the product',
    'nutrition_mismatch': 'value mis-read from the label, taken from another flavour/pack, or per-serving vs per-100 mix-up',
}


def main():
    apply = '--apply' in sys.argv
    d = lib.load()
    L = latest()
    LM = json.load(open(os.path.join(DATA, 'label_match.json'))) if os.path.exists(os.path.join(DATA, 'label_match.json')) else {}
    VR = json.load(open(os.path.join(DATA, 'vision_review.json'))) if os.path.exists(os.path.join(DATA, 'vision_review.json')) else {}
    for f in sorted(glob.glob(os.path.join(DATA, 'review', 'result*.json'))) + sorted(glob.glob(os.path.join(DATA, 'review', 'webresult*.json'))):
        try:
            for k, v in json.load(open(f)).items():
                if v.get('verdict') == 'not_found':
                    continue
                if v.get('source_url') and not v.get('image'):
                    v['image'] = v['source_url']
                    v['notes'] = f"[web search: {v.get('source_kind')}] " + (v.get('notes') or '')
                VR[k] = v
        except ValueError:
            print('bad review file', f)
    static = defaultdict(list)
    for i in static_checks.run(d):
        static[i['id']].append(i)
    ledger, issues, recheck, fixes = {}, [], [], []

    def issue(x, field, problem, ours, found, source, cause, action):
        issues.append(dict(id=x['id'], brand=x['b'], name=x['nm'], field=field, problem=problem, ours=ours, found=found,
                           source=source, likely_cause=cause, action=action))

    for x in d:
        ent = {'name': f"{x['b']} {x['nm']}", 'checked': TODAY, 'offers': [], 'links': [], 'nutrition': None,
               'static': [{k: i[k] for k in ('check', 'severity', 'detail')} for i in static.get(x['id'], []) if i['severity'] != 'info']}
        new_offs = []
        for o in x.get('offs') or []:
            c = check_offer(x, o, L.get(o['url']))
            c['trust'] = trust_price(c)
            ent['offers'].append(c)
            keep, newo = True, dict(o)
            st = c['status']
            if c.get('new_url'):
                newo['url'] = c['new_url']
                issue(x, 'offs.url', 'link was a category page / data feed, not the product', o['url'], c['new_url'], 'thewholetruthfoods.com/llmFeed.json', 'price read off a category grid; link never pointed at the product', 'fixed')
            if st == 'dead_link':
                keep = False
                issue(x, 'offs', 'listing page no longer exists', f"{o['p']} Rs{o['pr']}", f"HTTP {c.get('http')}", o['url'], CAUSES['dead_link'], 'removed offer')
            elif c.get('variant_flag'):
                keep = False
                issue(x, 'offs', 'listing is a different flavour/variant', f"{o['p']} Rs{o['pr']}", c['variant_flag'] + f" ({c.get('live_title')})", o['url'], CAUSES['variant'], 'removed offer')
            elif c.get('identity_flag') and st != 'price_ok':
                issue(x, 'offs', 'listing may be a different product', f"{o['p']} Rs{o['pr']}", c['identity_flag'] + f" ({c.get('live_title')})", o['url'], 'link copied from a search result for a similar product', 'recheck')
                recheck.append(dict(id=x['id'], what='link', reason=f"{o['p']}: {c['identity_flag']}: {c.get('live_title')}", url=o['url']))
            elif (c.get('size_ok') is False and c.get('size_evidence') == 'net_qty' and c.get('in_stock') and len(c.get('live_sizes') or []) == 1
                  and not c.get('identity_flag') and 0.6 <= (c['live_price'] / c['live_sizes'][0]) / (o['pr'] / o['sz']) <= 1.6):
                ns = c['live_sizes'][0]
                newo['sz'], newo['pr'] = ns, c['live_price']
                if c.get('live_mrp'):
                    newo['mrp'] = c['live_mrp']
                issue(x, 'offs.sz', 'pack size differs from listing (Net Qty on page)', f"{o['sz']:g} @ Rs{o['pr']}", f"{ns:g} @ Rs{c['live_price']}", o['url'], CAUSES['size_mismatch'], 'fixed')
            elif c.get('size_ok') is False and (st != 'price_ok' or c.get('size_evidence') in ('net_qty', 'variant')):
                issue(x, 'offs.sz', 'pack size differs from listing', f"{o['sz']:g}", f"{c.get('live_sizes')} ({c.get('live_title')})", o['url'], CAUSES['size_mismatch'], 'recheck')
                recheck.append(dict(id=x['id'], what='price/size', reason=f"{o['p']}: stored size {o['sz']:g} vs listing {c.get('live_sizes')}", url=o['url']))
            elif st == 'price_changed':
                lp = c['live_price']
                big = abs(lp - o['pr']) / o['pr']
                promo = c.get('live_mrp') and lp < 0.5 * c['live_mrp']
                if (c.get('size_ok') or (c.get('size_ok') is None and big <= 0.25 and not c.get('variant_ambiguous'))) and not promo and big < 0.6:
                    newo['pr'] = lp
                    if c.get('live_mrp'):
                        newo['mrp'] = c['live_mrp']
                    elif newo.get('mrp') and lp > newo['mrp']:
                        newo['mrp'] = None  # old MRP is stale (below the new price) and the page did not show one
                    issue(x, 'offs.pr', 'price differs from live listing', o['pr'], lp, o['url'],
                          CAUSES['price_changed'], 'fixed')
                else:
                    why = 'deep discount vs MRP (possible limited-time offer)' if promo else ('size not confirmed on page' if not c.get('size_ok') else f'price moved {big:.0%}')
                    issue(x, 'offs.pr', 'price differs from live listing', o['pr'], lp, o['url'], CAUSES['price_changed'], 'recheck')
                    recheck.append(dict(id=x['id'], what='price', reason=f"{o['p']}: ours {o['pr']} vs live {lp}; {why}", url=o['url']))
            elif st == 'no_price_on_page':
                u = o['url'].lower()
                if any(k in urlparse(u).netloc for k in static_checks.NEWS + static_checks.THIRD_PARTY) or re.search(r'/news/|press|launch', u):
                    why, cause = 'price source is a news/launch article', 'launch article price used as a shop listing'
                elif re.search(r'/categories/|/collections/[^/]+/?$|/collections/?$|/shop/?$|/brands?/', u) or u.rstrip('/').count('/') <= 2:
                    why, cause = 'link is a category/home page, not this product', 'price read off a category grid; link never pointed at the product'
                else:
                    why, cause = 'no price on the linked page', 'page changed, or price was taken from elsewhere'
                issue(x, 'offs', why, f"{o['p']} Rs{o['pr']}", 'no price on page', o['url'], cause, 'recheck')
                recheck.append(dict(id=x['id'], what='price', reason=f"{o['p']}: {why}", url=o['url']))
            elif st == 'out_of_stock':
                issue(x, 'offs', 'listing out of stock', f"{o['p']} Rs{o['pr']}", 'out of stock', o['url'], CAUSES['out_of_stock'], 'kept, low trust')
            elif st == 'price_ok' and c.get('live_mrp') and o.get('mrp') != c['live_mrp']:
                newo['mrp'] = c['live_mrp']
            if c.get('live_mrp') and c.get('live_price') and c['live_price'] < 0.5 * c['live_mrp'] and st in ('price_ok', 'price_changed'):
                recheck.append(dict(id=x['id'], what='price', reason=f"{o['p']}: {c['live_price']} is >50% below MRP {c['live_mrp']} (offer?) - confirm on a 2nd source", url=o['url']))
            if keep:
                new_offs.append((newo, c))
        # out-of-stock offers are dropped only when an in-stock offer exists
        instock = [n for n, c in new_offs if c['status'] in ('price_ok', 'price_changed')]
        final = []
        for n, c in new_offs:
            if c['status'] == 'out_of_stock' and instock:
                issues[-1:]  # already logged
                continue
            final.append(n)
        if apply:
            if final:
                x['offs'] = final
            elif x.get('offs'):
                x.pop('offs', None)
                x['est'] = True
        # links (w): dead / variant / known-wrong
        drop_w = set()
        for w in x.get('w') or []:
            if WRONG.get(w.get('url')) and x['id'] in WRONG[w['url']]['ids']:
                drop_w.add(w['url'])
                issue(x, 'w', 'link is for another product', w['p'], WRONG[w['url']]['why'], w['url'], 'link copied from a search result for a similar product', 'removed link')
                continue
            if 'bigbasket.com' in (w.get('url') or '') and not (L.get(w['url']) and L[w['url']].get('status') == 'ok'):
                import bb_slug_check
                sc = bb_slug_check.check(x, w['url'])
                if sc and sc['problems'] and (any('brand' in p or 'flavour' in p for p in sc['problems']) or sc['cover'] == 0):
                    drop_w.add(w['url'])
                    issue(x, 'w', 'link is for another product (BigBasket URL names it)', w['p'], sc['slug'] + ': ' + '; '.join(sc['problems']), w['url'], 'link copied from a search result for a similar product', 'removed link')
                    continue
            r = L.get(w['url'])
            if not r:
                continue
            e = {'url': w['url'], 'platform': w['p'], 'status': r['status'], 'fetched_at': r.get('fetched_at')}
            if r['status'] == 'not_found':
                e['action'] = 'dead link'
                issue(x, 'w', 'link page no longer exists', w['p'], f"HTTP {r.get('http')}", w['url'], CAUSES['dead_link'], 'removed link' if apply else 'remove link')
            ent['links'].append(e)
        if apply:
            x['w'] = [w for w in x.get('w') or [] if w.get('url') not in drop_w and not (L.get(w['url']) and L[w['url']]['status'] == 'not_found')]
        # nutrition
        lm = LM.get(x['id'])
        vr = VR.get(x['id'])
        if x.get('ok'):
            if vr:
                st_n = {'ok': 'verified_vision'}.get(vr['verdict'], vr['verdict'])
                if st_n == 'wrong':
                    st_n = 'corrected_from_label' if vr.get('confident') else 'differs_from_label_unconfirmed'
                ent['nutrition'] = {'status': st_n, 'source': vr.get('image'),
                                    'listing': (lm or {}).get('listing'), 'method': 'vision-agent', 'notes': vr.get('notes'),
                                    'label_serving_g': vr.get('label_serving_g')}
                if vr['verdict'] == 'wrong' and vr.get('label_per100'):
                    lab = vr['label_per100']
                    diffs = {f: (x['n'].get(f), lab[f]) for f in lab if lab[f] is not None and x['n'].get(f) is not None and abs(x['n'][f] - lab[f]) > max(0.6, 0.05 * lab[f])}
                    for f, (a, b) in diffs.items():
                        issue(x, 'n.' + f, 'nutrition value differs from label', a, b, vr.get('image'), vr.get('cause') or CAUSES['nutrition_mismatch'], 'fixed' if vr.get('confident') else 'recheck')
                    gone = [f for f in vr.get('fields_wrong') or [] if lab.get(f) is None and x['n'].get(f) is not None]
                    for f in gone:
                        issue(x, 'n.' + f, 'value not printed on the label', x['n'][f], 'not on label', vr.get('image'), 'value guessed or carried over from another product', 'fixed' if vr.get('confident') else 'recheck')
                    if apply and vr.get('confident'):
                        for f, v in lab.items():
                            if v is not None and f in x['n'] or (v is not None and f in ('pro', 'kcal', 'carb', 'sug', 'asug', 'fat', 'sfat', 'fib')):
                                x['n'][f] = v
                        for f in gone:
                            del x['n'][f]
                        lsv = vr.get('label_serving_g') or vr.get('sv')
                        if lsv and x.get('sv') and abs(lsv - x['sv']) / x['sv'] > 0.08:
                            issue(x, 'sv', 'serving size differs from the label', x['sv'], lsv, vr.get('image'), 'serving size taken from another pack/flavour', 'fixed')
                            x['sv'] = lsv
                    if not vr.get('confident'):
                        recheck.append(dict(id=x['id'], what='nutrition', reason='label differs but read not confident: ' + (vr.get('notes') or ''), url=vr.get('image')))
                elif vr['verdict'] == 'label_is_other_product':
                    issue(x, 'im/label', 'label image on the listing is a different product or flavour', '', vr.get('notes') or '', vr.get('image'), 'shop photo gallery mixes variants', 'recheck')
                    recheck.append(dict(id=x['id'], what='nutrition', reason='only label found is for another product/flavour: ' + (vr.get('notes') or ''), url=vr.get('image')))
                elif vr['verdict'] == 'unreadable':
                    recheck.append(dict(id=x['id'], what='nutrition', reason='label image unreadable', url=vr.get('image')))
            elif lm and lm.get('verdict') == 'match_scaled':
                ent['nutrition'] = {'status': 'verified_scaled', 'source': lm.get('image') or lm.get('listing'), 'method': 'ocr-auto' if lm.get('image') else 'page-text',
                                    'note': f"label is per {lm['implied_serving']} g/ml serving; all nutrients proportional to ours"}
                if x.get('sv') and abs(lm['implied_serving'] - x['sv']) / x['sv'] > 0.08:
                    issue(x, 'sv', 'serving size differs from the label', x['sv'], lm['implied_serving'], lm.get('image') or lm.get('listing'), 'serving size taken from another pack/flavour', 'recheck')
                    recheck.append(dict(id=x['id'], what='serving', reason=f"label serving looks like {lm['implied_serving']} vs ours {x['sv']}", url=lm.get('image') or lm.get('listing')))
            elif lm and lm.get('verdict') in ('match', 'match_minor'):
                ent['nutrition'] = {'status': 'verified_ocr', 'source': lm.get('image') or lm['listing'], 'listing': lm['listing'], 'method': 'ocr-auto' if lm.get('image') else 'page-text',
                                    'basis': sorted({v['match'] for v in lm['cmp'].values() if v['match']}), 'unmatched_fields': lm.get('bad_fields')}
            elif lm and lm.get('verdict') == 'mismatch':
                ent['nutrition'] = {'status': 'ocr_mismatch_pending_review', 'source': lm.get('image') or lm['listing'], 'bad_fields': lm.get('bad_fields')}
            else:
                ent['nutrition'] = {'status': 'no_label_image_found'}
                recheck.append(dict(id=x['id'], what='nutrition', reason='no label image found on any listing', url=''))
        else:
            ent['nutrition'] = {'status': 'missing_on_site'}
        # rule-check findings (static_checks.py) that live data did not already settle
        nstat = (ent['nutrition'] or {}).get('status')
        for si in static.get(x['id'], []):
            if si['severity'] == 'info' or si['check'] in ('P3_size_vs_url', 'P4_offer_spread', 'L1_flavour_vs_url', 'L2_shared_url', 'P0_platform_domain'):
                continue
            if si['check'].startswith('N'):
                if nstat in ('verified_ocr', 'verified_scaled', 'verified_vision'):
                    act = 'none: label itself prints these numbers'
                else:
                    act = 'recheck'
                    recheck.append(dict(id=x['id'], what='nutrition', reason=f"{si['check']}: {si['detail']}", url=''))
            else:
                act = 'recheck'
                recheck.append(dict(id=x['id'], what='price', reason=f"{si['check']}: {si['detail']}", url=''))
            issue(x, si['field'], si['check'] + ': ' + si['detail'], '', '', 'rule check', si['likely_cause'], act)
        # trust summary
        tp = max([c['trust'] for c in ent['offers']] or [0])
        ent['trust'] = {'price': tp, 'nutrition': {'verified_ocr': 0.9, 'verified_scaled': 0.85, 'verified_vision': 0.95, 'label_is_other_product': 0.4,
                                                   'corrected_from_label': 0.9, 'differs_from_label_unconfirmed': 0.4, 'wrong': 0.9 if vr and vr.get('confident') else 0.4,
                                                   'ocr_mismatch_pending_review': 0.4, 'no_label_image_found': 0.5,
                                                   'missing_on_site': 0, 'unreadable': 0.4}.get((ent['nutrition'] or {}).get('status'), 0.5),
                        'sources_checked': len([c for c in ent['offers'] if c['status'] not in ('not_fetched', 'unverified_bigbasket_blocks_bots')])}
        ledger[x['id']] = ent
    if apply:
        ch = lib.recompute(d)
        lib.save(d)
        print('derived-field changes:', len(ch))
    json.dump(ledger, open(os.path.join(V, 'ledger.json'), 'w'), indent=1, ensure_ascii=False)
    for name, rows, cols in (('issues.csv', issues, ['id', 'brand', 'name', 'field', 'problem', 'ours', 'found', 'source', 'likely_cause', 'action']),
                             ('recheck.csv', recheck, ['id', 'what', 'reason', 'url'])):
        with open(os.path.join(V, name), 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    if apply:
        # permanent history of what was changed and why (issues.csv only shows the latest run)
        logp = os.path.join(V, 'fixes_log.csv')
        new = not os.path.exists(logp)
        with open(logp, 'a', newline='') as f:
            cols = ['date', 'id', 'brand', 'name', 'field', 'problem', 'ours', 'found', 'source', 'likely_cause', 'action']
            w = csv.DictWriter(f, fieldnames=cols)
            if new:
                w.writeheader()
            for i in issues:
                if i['action'].startswith(('fixed', 'removed')):
                    w.writerow({'date': TODAY, **{k: i.get(k) for k in cols[1:]}})
    print('issues:', Counter((i['problem'].split(':')[0], i['action']) for i in issues).most_common())
    print('recheck rows:', len(recheck), Counter(r['what'] for r in recheck))
    print('offer statuses:', Counter(c['status'] for e in ledger.values() for c in e['offers']))
    print('nutrition:', Counter((e['nutrition'] or {}).get('status') for e in ledger.values()))


if __name__ == '__main__':
    main()
