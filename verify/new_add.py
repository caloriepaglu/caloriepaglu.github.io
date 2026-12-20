"""Add new products (verify/new_products.csv, priority A) to the catalogue, with the same checks as existing ones.

    python3 verify/match_search.py new            # search cards -> listing URLs per new product (data/search/new_urls.json)
    python3 verify/fetch.py --urls verify/data/search/new_urls.json --max-age 0
    python3 verify/new_add.py collect             # listings + gallery images per new product
    python3 verify/new_add.py ocr                 # download + OCR the images (shared cache with labels.py)
    python3 verify/new_add.py batches             # agent batches: read the label, confirm identity, describe the product
    python3 verify/new_add.py build [--dry]       # products from agent results that pass every check -> products.json (as links)
    python3 verify/add_prices.py --apply          # confirmed listings that pass the price rules become offers
    python3 verify/new_add.py prune               # new products that got no verified price are taken out again (kept for later)

A new product goes live only when:
  * the agent read a real nutrition table for this exact product and flavour (same_product, confidence high),
  * the values pass fill_missing.check (energy vs macros, sugar <= carbs, ...),
  * it is not already in the catalogue (fuzzy name + brand + flavour check against every product),
  * and at least one listing passes add_prices.py (identity, flavour, pack size, stock, price sanity).
"""
import csv, datetime, glob, json, os, re, sys
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib
import labels
from fill_missing import check, label_score
from reconcile import flavour_conflict

S = os.path.join(lib.ROOT, 'verify', 'data', 'search')
NP = os.path.join(lib.ROOT, 'verify', 'data', 'newprod')
CANDS = os.path.join(NP, 'cands.json')
ADDED = os.path.join(NP, 'added.json')
CATS = ['Bars', 'Chips & puffs', 'Wafers & cookies', 'Peanut butter & spreads', 'Oats, muesli & cereal', 'Bread, atta & staples',
        'Makhana & roasted', 'Shakes', 'Yogurt & skyr', 'Milk, lassi & curd', 'Ice cream & desserts', 'Paneer & tofu',
        'Soya & ready-to-cook', 'Meat snacks', 'Protein water']
FL2 = ['chocolate', 'plain', 'masala', 'berry', 'peanut', 'coffee', 'tropical', 'nut', 'vanilla', 'caramel', 'date']
FM = ['bar', 'bag', 'jar', 'sack', 'box', 'cookie', 'cup', 'wafer', 'bottle', 'tub', 'carton', 'block', 'bites', 'water', 'can', 'loaf']
TAGS = ['gluten-free', 'keto', 'no added sugar', 'not fried', 'sugar-free', 'vegan', 'whey']


def collect():
    os.makedirs(NP, exist_ok=True)
    Q = {q['key']: q for q in json.load(open(os.path.join(S, 'new_A.json')))}
    M = json.load(open(os.path.join(S, 'new_matches.json')))
    L = labels.latest_listings()
    out = {}
    for k, hits in M.items():
        ls = []
        for h in hits:
            r = L.get(h['url'])
            if not r or r.get('status') in ('error', 'blocked', 'not_found'):
                continue
            ls.append({'url': h['url'], 'platform': r['platform'], 'status': r.get('status'), 'title': r.get('variant') or r.get('title'),
                       'price': r.get('price'), 'mrp': r.get('mrp'), 'in_stock': r.get('in_stock'), 'net_qty': r.get('net_qty_text'),
                       'text': ((r.get('nutrition_text') or '') + ' ' + (r.get('nutrition_page_text') or '') + ' ' + (r.get('bullets') or '') + ' ' + (r.get('details') or ''))[:2500],
                       'images': [u for u in (r.get('images') or []) if u and u.startswith('http')][:12]})
        if ls:
            out[k] = {'q': Q[k], 'listings': ls}
    json.dump(out, open(CANDS, 'w'), indent=0, ensure_ascii=False)
    print('new products with a loaded listing:', len(out), '| images:', sum(len(l['images']) for v in out.values() for l in v['listings']))


def ocr():
    os.makedirs(labels.IMG, exist_ok=True); os.makedirs(labels.OCR, exist_ok=True)
    C = json.load(open(CANDS))
    urls = sorted({u for v in C.values() for l in v['listings'] for u in l['images']})
    todo = [u for u in urls if not os.path.exists(os.path.join(labels.OCR, labels.h(u) + '.json'))]
    print('images to OCR:', len(todo), 'of', len(urls), flush=True)
    with ThreadPoolExecutor(8) as dl, ProcessPoolExecutor(5) as px:
        paths = list(dl.map(labels._download, todo))
        ok = [(u, p) for u, p in paths if p]
        for (u, p), res in zip(ok, px.map(labels._ocr_one, [p for _, p in ok], chunksize=4)):
            json.dump({'url': u, 'lines': res}, open(os.path.join(labels.OCR, labels.h(u) + '.json'), 'w'))
        for u, p in paths:
            if not p:
                json.dump({'url': u, 'lines': [], 'error': 'download failed'}, open(os.path.join(labels.OCR, labels.h(u) + '.json'), 'w'))


def batches(n_per=10):
    C = json.load(open(CANDS))
    items = []
    for k, v in C.items():
        ranked, front = [], []
        for l in v['listings']:
            for i, u in enumerate(l['images']):
                p = os.path.join(labels.OCR, labels.h(u) + '.json')
                f = os.path.relpath(os.path.join(labels.IMG, labels.h(u) + '.png'), lib.ROOT)
                if i == 0 and os.path.exists(os.path.join(lib.ROOT, f)):
                    front.append({'file': f, 'url': u})
                if not os.path.exists(p):
                    continue
                o = json.load(open(p))
                if not isinstance(o.get('lines'), list) or not o['lines']:
                    continue
                lab = labels.parse_label(o['lines'])
                ranked.append((label_score(lab) + (6 if lab['is_label'] else 0), {'file': f, 'url': u, 'listing': l['url'], 'ocr_text': lab['text'][:700]}))
        ranked.sort(key=lambda t: -t[0])
        q = v['q']
        items.append({'key': k, 'name_seen': q['name'], 'brand_guess': q['brand'], 'category_guess': q['cat'], 'sizes_seen': q['sizes'],
                      'listings': [{kk: l[kk] for kk in ('url', 'platform', 'title', 'price', 'mrp', 'in_stock', 'net_qty', 'text')} for l in v['listings']],
                      'front_images': front[:2], 'label_images': [e for s, e in ranked if s >= 4][:4]})
    for f in glob.glob(os.path.join(NP, 'batch*.json')):
        os.remove(f)
    for i in range(0, len(items), n_per):
        json.dump(items[i:i + n_per], open(os.path.join(NP, f'batch{i // n_per:02d}.json'), 'w'), indent=1, ensure_ascii=False)
    print('items', len(items), '| with a label-like image:', sum(1 for x in items if x['label_images']), '| batches', (len(items) + n_per - 1) // n_per)


def norm_name(x):
    return lib.norm(f"{x['b']} {x['nm']} {x.get('v') or ''}")


def dup_of(p, d):
    """an existing product that is the same item (brand + name + flavour)"""
    from rapidfuzz import fuzz
    best = None
    for x in d:
        if lib.norm(x['b']).replace(' ', '')[:6] != lib.norm(p['b']).replace(' ', '')[:6]:
            continue
        sc = fuzz.token_set_ratio(norm_name(p), norm_name(x))
        ex, mi = flavour_conflict(f"{p['nm']} {p.get('v') or ''}", f"{x['nm']} {x.get('v') or ''}")
        if sc >= 90 and not ex and not mi and x['c'] == p['c'] and (not best or sc > best[1]):
            best = (x['id'], sc)
    return best


def build(dry=False):
    d = lib.load()
    today = datetime.date.today().isoformat()
    res = []
    for f in sorted(glob.glob(os.path.join(NP, 'result*.json'))):
        res += json.load(open(f))
    nxt = 1 + max([int(x['id'][1:]) for x in d if x['id'].startswith('d')] or [0])
    added, held, seen = [], [], {}
    for r in res:
        p = r.get('product') or {}
        v = {k: (r.get('per100') or {}).get(k) for k in ('pro', 'kcal', 'carb', 'sug', 'asug', 'fat', 'sfat', 'fib')}
        probs = [] if r.get('status') == 'ok' else [f"status {r.get('status')}"]
        if not probs:
            probs += check(v)
            if not r.get('same_product'): probs.append('label may be another product/flavour')
            if r.get('confidence') != 'high': probs.append(f"confidence {r.get('confidence')}")
            if p.get('c') not in CATS: probs.append(f"category {p.get('c')}")
            if p.get('u') not in ('g', 'ml'): probs.append(f"unit {p.get('u')}")
            if not p.get('b') or not p.get('nm'): probs.append('no brand/name')
            if not (r.get('serving_g') or p.get('sv')): probs.append('no serving')
            if not (v.get('pro') and v['pro'] >= 5): probs.append('protein under 5 g/100')
            urls = [l['url'] for l in r.get('listings') or [] if l.get('same')]
            if not urls: probs.append('no listing confirmed as this product')
        if not probs:
            du = dup_of(p, d)
            if du: probs.append(f'already in catalogue as {du[0]} (score {du[1]:.0f})')
            key = norm_name(p)
            if key in seen: probs.append(f'same as new {seen[key]}')
        if probs:
            held.append((r['key'], p.get('b'), p.get('nm'), probs)); continue
        pid = f'd{nxt}'; nxt += 1
        seen[norm_name(p)] = r['key']
        tg = [t for t in (p.get('tg') or []) if t in TAGS]
        x = {'id': pid, 'b': p['b'], 'nm': p['nm'], 'v': p.get('v') or None, 'c': p['c'], 'u': p['u'],
             'sv': float(r.get('serving_g') or p['sv']), 'n': {k: (round(float(v[k]), 2) if v[k] is not None else None) for k in v},
             'ok': True, 'src': ['D'], 'dt': today, 'ns': r.get('source_label') or 'pack label (image)',
             'fl2': p.get('fl2') if p.get('fl2') in FL2 else 'plain', 'fm': p.get('fm') if p.get('fm') in FM else 'bag',
             'pr': 'cook' if p.get('pr') == 'cook' else 'ready', 'ps': p.get('ps'), 'sw': p.get('sw'), 'cl': p.get('cl'),
             'w': [{'p': plat(u), 'url': u, 'k': 'link'} for u in urls],
             'notes': [f"Added {today} from shop search ({r['key']}); label: {r.get('source_url') or ''}"]}
        if tg: x['tg'] = tg
        x = {k: v for k, v in x.items() if v is not None}
        x['_front'] = r.get('front_image')
        d.append(x); added.append((r['key'], pid, x))
    print('new products:', len(added), '| held:', len(held))
    for k, b, nm, pr in held:
        print('  HOLD', k, b, (nm or '')[:40], pr)
    if dry:
        for k, pid, x in added:
            print('  ADD', pid, x['b'], '|', x['nm'], '|', x.get('v'), '|', x['c'], x['n']['pro'], x['n']['kcal'], len(x['w']), 'links')
        return
    for k, pid, x in added:
        fr = x.pop('_front', None)
        if fr and save_thumb(fr, pid):
            x['im'] = f'img/{pid}.webp'
    lib.recompute(d); lib.save(d)
    json.dump([{'key': k, 'id': pid} for k, pid, x in added], open(ADDED, 'w'), indent=0)
    with open(os.path.join(NP, 'held.csv'), 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['key', 'brand', 'name', 'why'])
        for k, b, nm, pr in held:
            w.writerow([k, b, nm, '; '.join(pr)])


def plat(u):
    from add_links import platform
    return platform(u, None)


def save_thumb(url, pid):
    """front-of-pack photo -> img/<id>.webp, 480 px max (same as the photo kit)"""
    import io, urllib.request
    from PIL import Image
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        im = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=30).read())).convert('RGB')
        im.thumbnail((480, 480))
        im.save(os.path.join(lib.ROOT, 'img', f'{pid}.webp'), 'WEBP', quality=80)
        return True
    except Exception as e:
        print('  thumb failed', pid, type(e).__name__)
        return False


def prune():
    """new products that did not get a verified price leave the catalogue again (kept in data/newprod/unpriced.json)"""
    d = lib.load()
    ids = {a['id'] for a in json.load(open(ADDED))}
    gone = [x for x in d if x['id'] in ids and not x.get('c10')]
    d = [x for x in d if not (x['id'] in ids and not x.get('c10'))]
    for x in gone:
        p = os.path.join(lib.ROOT, 'img', x['id'] + '.webp')
        if os.path.exists(p):
            os.remove(p)
    lib.recompute(d); lib.save(d)
    json.dump(gone, open(os.path.join(NP, 'unpriced.json'), 'w'), indent=0, ensure_ascii=False)
    print('kept', len(ids) - len(gone), 'new products with a verified price | taken out (no price):', len(gone))


if __name__ == '__main__':
    a = sys.argv[1]
    if a == 'build':
        build(dry='--dry' in sys.argv)
    else:
        {'collect': collect, 'ocr': ocr, 'batches': batches, 'prune': prune}[a]()
