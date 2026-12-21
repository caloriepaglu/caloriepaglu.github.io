"""Add prices for scored products that have shop links but no captured price (so no ₹ per 10 g, no map dot).

    python3 verify/add_prices.py            # dry run: one decision line per product
    python3 verify/add_prices.py --apply    # add the accepted offers; held ones go to recheck.csv

Uses listing pages already fetched by fetch.py (verify/data/listings.jsonl); run
`python3 verify/fetch.py --ids <ids>` first for links not fetched yet.
A listing becomes an offer only when ALL hold:
  * page fetched OK with a price, item in stock (out-of-stock prices are not trusted),
  * same product: brand on the listing title (shop sites) and >=50% of our name words; no flavour conflict,
  * pack size known: Net Qty on the page, a size in the title/variant, or "N bars/pieces" x our serving weight
    (only for single-serve foods like bars and cookies),
  * pack size >= one serving, and not a multi-flavour assorted pack,
  * price not under 50% of MRP (likely a limited-time deal; needs a second shop),
  * price per 100 g within 1/3x..3x of the category median (else probably the wrong pack size).
"""
import csv, json, os, re, sys, statistics
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib
import reconcile as R
import labels

TODAY = date.today().isoformat()
COUNT_RE = re.compile(r'(?:pack|box|combo|set)\s*of\s*(\d+)|(\d+)\s*(?:bars?|pcs|pieces|cookies|units|sachets|packs|bottles|cans|cups)\b|(\d+)\s*bar\(s\)', re.I)
SINGLE_SERVE = {'Bars', 'Wafers & cookies', 'Protein water', 'Shakes', 'Milk, lassi & curd', 'Yogurt & skyr', 'Ice cream & desserts'}
SIBS, PRICED = {}, {}
ASSORTED = re.compile(r'assorted|variety|mixed flavou?rs?|combo of (?:different|assorted)|trial pack|sampler', re.I)


def stock_ok(v):
    return v is True


ONEMG_EACH = re.compile(r'\((\d+(?:\.\d+)?)\s*(gm|g|ml)\s+each\)', re.I)
ONEMG_BUY = re.compile(r'buy (?:a |an )?(?:box|combo pack|packet|pack|bucket|jar|bottle|pouch|tin|can|container|carton|tub) of (\d+(?:\.\d+)?)\s*([a-z]+)', re.I)


def onemg_size(x, title):
    """1mg titles: '<name> (35gm Each) <flavour>: Buy box of 5.0 bars at best price' or 'Buy jar of 925.0 gm Butter'"""
    m = ONEMG_BUY.search(title or '')
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2).lower()
    if unit in ('gm', 'g', 'ml'):
        return [n], '1mg pack weight'
    if unit in ('kg', 'l', 'ltr', 'litre'):
        return [n * 1000], '1mg pack weight'
    e = ONEMG_EACH.search(title)
    if e:
        return [n * float(e.group(1))], f'1mg {n:g} x {e.group(1)}{e.group(2)}'
    if x['c'] == 'Bars' and x.get('sv') and unit.startswith('bar'):
        return [n * x['sv']], f'1mg {n:g} bars x serving {x["sv"]:g}'
    return [], None


def sizes_for(x, r, vtext):
    """(size, evidence) candidates for the pack this listing price buys"""
    if '1mg.com' in (r.get('host') or r.get('url') or ''):
        got = onemg_size(x, r.get('title'))
        if got is not None:
            return got
    nq = R.page_net_qty(r) if not r.get('variants') else ''
    if nq:
        t = R.pack_totals(nq)
        if t:
            return t, 'net_qty'
    t = R.pack_totals(vtext)
    if t:
        return t, 'title'
    if x['c'] in SINGLE_SERVE and x.get('sv') and not x.get('svt'):
        ks = {int(next(g for g in m.groups() if g)) for m in COUNT_RE.finditer(vtext)}
        if len(ks) == 1:
            k = ks.pop()
            return [k * x['sv']], f'{k} x serving {x["sv"]:g}'
    return [], None


def candidates(x, r):
    """one (price, mrp, in_stock, text, variant) per purchasable option on the page"""
    base = ' '.join(filter(None, [r.get('variant'), r.get('title')]))
    if r.get('variants') and len(r['variants']) > 1:
        ours = x['nm'] + ' ' + (x.get('v') or '')
        out = []
        for v in r['variants']:
            extra, missing = R.flavour_conflict(ours, v.get('title') or '')
            if extra and missing:
                continue
            out.append((float(v['price']), v.get('mrp'), v.get('available'), (r.get('title') or '') + ' | ' + (v.get('title') or ''), v.get('title')))
        return out
    return [(float(r['price']), R.live_mrp(r), r.get('in_stock'), base, None)]


def decide(x, w, r, med):
    o = {'url': w['url'], 'p': w['p'], 'pr': float(r['price']), 'sz': 1}
    chk = R.check_offer(x, o, r)          # identity + flavour checks
    if chk.get('identity_flag'):
        return None, 'identity: ' + chk['identity_flag']
    if chk.get('variant_flag'):
        return None, 'flavour: ' + chk['variant_flag']
    best, why = None, []
    # our variant (flavour) must be on the listing: flavour word lists miss names like 'Fruits & Nut' vs 'Cafe Mocha'
    vw = [t for t in lib.norm(x.get('v') or '').split() if len(t) > 2 and t not in ('and', 'with', 'the', 'flavour', 'flavor')]
    for price, mrp, stock, text, vt in candidates(x, r):
        if vw:
            live = set(lib.norm(text).split())
            hit = sum(1 for t in vw if t in live) / len(vw)
            if hit < 0.5:
                why.append(f"variant '{x['v']}' not on listing"); continue
        priced = [y for y in PRICED.get(w['url'], []) if y != x['id']]
        if priced:
            why.append('listing already priced on ' + ','.join(priced) + ' (possible duplicate product)'); continue
        others = [y for y in SIBS.get(w['url'], []) if y != x['id']]
        if others:
            why.append('same listing linked from ' + ','.join(others) + ' (possible duplicate products)'); continue
        if ASSORTED.search(text) and not ASSORTED.search(x['nm'] + ' ' + (x.get('v') or '')):
            why.append('assorted pack'); continue
        sizes, ev = sizes_for(x, r, text)
        if len(sizes) != 1:
            why.append('pack size unclear' if not sizes else f'several sizes {sizes[:3]}'); continue
        sz = sizes[0]
        if x.get('sv') and sz < 0.9 * x['sv']:
            why.append(f'pack {sz:g} < serving {x["sv"]:g}'); continue
        if mrp is not None and mrp < price:
            mrp = None
        per = price / sz * 100
        if not stock_ok(stock):
            why.append('out of stock' if stock is False else 'stock unknown'); continue
        if mrp and price < 0.5 * mrp:
            why.append(f'deep discount {price:g} vs MRP {mrp:g}'); continue
        if med and not (med / 3 <= per <= med * 3) and x['id'] not in PRICE_OK:  # PRICE_OK: pack size + price checked by hand
            why.append(f'per 100 {per:.0f} vs category median {med:.0f}'); continue
        cand = {'p': w['p'], 'pr': round(price, 2), 'mrp': round(mrp, 2) if mrp else None, 'sz': round(sz, 1), 'per': round(per, 2),
                'url': w['url'], '_ev': ev, '_variant': vt}
        if not best or cand['per'] < best['per']:
            best = cand
    return best, '; '.join(dict.fromkeys(why)) or 'no option'


PRICE_OK = json.load(open(os.path.join(lib.ROOT, 'verify', 'data', 'fill', 'price_ok.json'))) if os.path.exists(os.path.join(lib.ROOT, 'verify', 'data', 'fill', 'price_ok.json')) else {}


def main(apply=False):
    d = lib.load()
    L = labels.latest_listings()
    global SIBS, PRICED
    SIBS, PRICED = {}, {}
    for x in d:
        for o in x.get('offs') or []:
            PRICED.setdefault(o['url'], []).append(x['id'])
    for x in d:
        if x.get('ok') and not x.get('c10'):
            for w in x.get('w') or []:
                SIBS.setdefault(w.get('url'), []).append(x['id'])
    meds = {}
    for x in d:
        if x.get('ppu'):
            meds.setdefault((x['c'], x['u']), []).append(x['ppu'])
    meds = {k: statistics.median(v) for k, v in meds.items() if len(v) >= 3}
    added, held, nothing = [], [], []
    for x in d:
        if not x.get('ok') or x.get('c10'):
            continue
        got, reasons = [], []
        for w in x.get('w') or []:
            r = L.get(w.get('url'))
            if not r:
                reasons.append(f'{w["p"]}: not fetched'); continue
            if r.get('status') != 'ok' or not r.get('price'):
                reasons.append(f'{w["p"]}: {r.get("status")}'); continue
            c, why = decide(x, w, r, meds.get((x['c'], x['u'])))
            if c:
                got.append(c)
            else:
                reasons.append(f'{w["p"]}: {why}')
                held.append((x, w, why))
        if got:
            added.append((x, got))
        else:
            nothing.append((x, reasons))
    for x, got in added:
        print('ADD ', x['id'], x['b'][:14], '|', x['nm'][:38], '|', ' ; '.join(f"{c['p']} ₹{c['pr']:g}/{c['sz']:g}{x['u']} ({c['_ev']}{', ' + c['_variant'] if c['_variant'] else ''})" for c in got))
    for x, reasons in nothing:
        print('NONE', x['id'], x['b'][:14], '|', x['nm'][:38], '|', ' ; '.join(reasons)[:220])
    print(f'\nproducts gaining a price: {len(added)} | still none: {len(nothing)}')
    if not apply:
        return
    log = os.path.join(lib.ROOT, 'verify', 'fixes_log.csv')
    with open(log, 'a', newline='') as fh:
        wr = csv.writer(fh)
        for x, got in added:
            offs = x.get('offs') or []
            for c in got:
                c = {k: v for k, v in c.items() if not k.startswith('_')}
                if c['mrp'] is None:
                    c.pop('mrp')
                offs.append(c)
                x['w'] = [w for w in x.get('w') or [] if w.get('url') != c['url']]
                wr.writerow([TODAY, x['id'], x['b'], x['nm'], 'offs+', '', f"{c['p']} ₹{c['pr']} for {c['sz']}{x['u']}", c['url'], 'price added: link had no captured price'])
            x['offs'] = sorted(offs, key=lambda o: o['per'])
            if not x['w']:
                x.pop('w')
    lib.recompute(d)
    lib.save(d)
    rc = os.path.join(lib.ROOT, 'verify', 'recheck.csv')
    rows = list(csv.reader(open(rc)))
    hdr, body = rows[0], [r for r in rows[1:] if r and r[1] != 'price_missing']
    gained = {x['id'] for x, _ in added}
    for x, w, why in held:
        if x['id'] not in gained and re.search(r'out of stock|discount|median|several sizes|pack size unclear|stock unknown|duplicate|variant', why):
            body.append([x['id'], 'price_missing', f'{w["p"]}: {why}', w['url']])
    with open(rc, 'w', newline='') as fh:
        wr = csv.writer(fh); wr.writerow(hdr); wr.writerows(body)


if __name__ == '__main__':
    main('--apply' in sys.argv)
