"""Match shop search results (search_urls.py) to products.

    python3 verify/match_search.py catalog     # -> data/links/result_search.json (feed to add_links.py add)
    python3 verify/match_search.py new         # -> data/search/new_urls.json + new_matches.json (for new products)

A card matches when it names the brand, its words cover the product's name and flavour (fuzzy >= 85),
and it has no flavour word the product lacks (or lacks one the product has). This is only a first
filter: every URL still has to pass the live-page checks in add_prices.py / reconcile.check_offer.
"""
import json, os, re, sys
from rapidfuzz import fuzz

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib
from reconcile import flavour_conflict

S = os.path.join(lib.ROOT, 'verify', 'data', 'search')
L = os.path.join(lib.ROOT, 'verify', 'data', 'links')
NOISE = re.compile(r'\bADD\b|₹\s?[\d,]+(\.\d+)?|\d+% OFF|\b\d+ MINS?\b|sold out|notify me|out of stock|bestseller|\bnew\b|\bOFF\b|'
                   r'\d(\.\d)? out of 5 stars.*$|\(\d[\d,.kK]*\)|M\.R\.P:?|FREE delivery.*$|Get it by.*$|sponsored|limited time deal', re.I)
PLAT = {'zepto': 'Zepto', 'blinkit': 'Blinkit', 'amazon': 'Amazon', 'flipkart': 'Flipkart'}


def card_name(t):
    return ' '.join(NOISE.sub(' ', t).split())[:220]


def brand_ok(brand, text):
    b = lib.norm(re.sub(r'\(.*?\)', '', brand)).replace(' ', '')
    t = lib.norm(text).replace(' ', '')
    return b[:6] in t if len(b) >= 4 else lib.norm(brand) in lib.norm(text).split()


def best_cards(rows, target, brand):
    out = {}
    for r in rows:
        for c in r['cards']:
            nm = card_name(c['text'])
            if not brand_ok(brand, nm):
                continue
            sc = fuzz.token_set_ratio(lib.norm(target), lib.norm(nm))
            extra, missing = flavour_conflict(target, nm)
            if sc < 85 or extra or missing:
                continue
            k = r['site']
            if k not in out or sc > out[k]['score']:
                out[k] = {'site': k, 'url': c['href'], 'card': nm, 'score': sc}
    return list(out.values())


def load(name):
    rows = {}
    import glob
    for p in [os.path.join(S, name + '.jsonl')] + sorted(glob.glob(os.path.join(S, name + '_?.jsonl'))):  # one file per parallel browser
        if os.path.exists(p):
            for l in open(p):
                r = json.loads(l)
                rows.setdefault(r['key'], []).append(r)
    return rows


def catalog():
    d = {x['id']: x for x in lib.load()}
    rows = load('catalog')
    res, n = [], 0
    for pid, rs in rows.items():
        x = d.get(pid)
        if not x or x.get('c10'):
            continue
        target = f"{x['nm']} {x.get('v') or ''}"
        hits = best_cards(rs, target, x['b'])
        if hits:
            n += 1
            res.append({'id': pid, 'urls': [{'platform': PLAT[h['site']], 'url': h['url'], 'why': f"search card '{h['card'][:90]}' score {h['score']:.0f}"} for h in hits]})
    os.makedirs(L, exist_ok=True)
    json.dump(res, open(os.path.join(L, 'result_search.json'), 'w'), indent=1, ensure_ascii=False)
    print('searched', len(rows), '| products with a matching card:', n, '| urls:', sum(len(r['urls']) for r in res))


def new():
    Q = {q['key']: q for q in json.load(open(os.path.join(S, 'new_A.json')))}
    rows = load('newA')
    urls, matches = [], {}
    for k, rs in rows.items():
        q = Q[k]
        hits = best_cards(rs, q['q'], q['brand'])
        if hits:
            matches[k] = hits
            for h in hits:
                urls.append({'url': h['url'], 'platform': PLAT[h['site']], 'ids': [k]})
    json.dump(urls, open(os.path.join(S, 'new_urls.json'), 'w'), indent=0)
    json.dump(matches, open(os.path.join(S, 'new_matches.json'), 'w'), indent=1, ensure_ascii=False)
    print('searched', len(rows), '| matched', len(matches), '| urls', len(urls))


if __name__ == '__main__':
    {'catalog': catalog, 'new': new}[sys.argv[1]]()
