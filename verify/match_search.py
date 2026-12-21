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


PREFIX = re.compile(r"^(amazon'?s choice|best ?seller|currently unavailable|limited time deal|top rated|hot deal|new launch|\s)+", re.I)
PG = re.compile(r'(\d+(?:\.\d+)?)\s*g(?:m|ms)?\s*(?:of\s*)?protein', re.I)
STOPN = {'and', 'with', 'of', 'the', 'n', 'in', 'high', 'rich', 'pack', 'g', 'gm'}


def brand_ok(brand, text):
    """the brand must open the card title (shop titles start with the brand)"""
    b = lib.norm(re.sub(r'\(.*?\)', '', brand)).replace(' ', '')
    head = ''.join(lib.norm(PREFIX.sub('', text)).split()[:4])
    return b in head or (len(b) > 8 and b[:8] in head)


MARKET = {'no', 'zero', 'truly', 'natural', 'premium', 'healthy', 'protein', 'bar', 'bars', 'grams', 'blend',
          'sweetened', 'raw', 'cold', 'pressed', 'fiber', 'fibre', 'millets', 'omega', 'a', 'whey', 'date'}


def short_name(q):
    """a shop listing name minus its marketing tail: text before the first , | or ' - ', no brackets"""
    q = re.split(r',|\||\s[-–]\s', re.sub(r'\(.*?\)', '', q))[0]
    return q


def name_ok(name, card, cover=0.85, drop=()):
    """most of our product-name words are on the card, and protein grams in both names agree"""
    nw = {w for w in lib.norm(re.sub(r'\(.*?\)', '', name)).split() if w not in STOPN and w not in drop and not w.isdigit()}
    cw = set(lib.norm(card).split())
    cw |= {w.rstrip('s') for w in cw}
    flat = ''.join(lib.norm(card).split())
    hit = {w for w in nw if w in cw or w.rstrip('s') in cw or (len(w) >= 4 and w in flat)}
    if nw and len(hit) / len(nw) < cover:
        return False
    a, b = {float(x) for x in PG.findall(name)}, {float(x) for x in PG.findall(card)}
    return not (a and b and not a & b)


STOPV = {'and', 'with', 'flavour', 'flavor', 'flavoured', 'the', 'of', 'n', 'in'}


def best_cards(rows, target, brand, variant=None, name=None, cover=0.85, drop=()):
    out = {}
    vw = {w for w in lib.norm(variant or '').split() if w not in STOPV and not w.isdigit()}
    name = name or target
    for r in rows:
        for c in r['cards']:
            nm = card_name(c['text'])
            if not brand_ok(brand, nm):
                continue
            sc = fuzz.token_set_ratio(lib.norm(target), lib.norm(nm))
            # flavour words only from the product-name part of the title: shop titles append claims
            # like "| With Dark Chocolate | Sweetened with Stevia" that are not the flavour
            head = re.split(r'\||\(|,', nm)[0]
            if len(head.split()) < 4:
                head = nm.split('|')[0]
            extra, _ = flavour_conflict(target, head)
            _, missing = flavour_conflict(target, nm)
            if sc < 85 or extra or missing:
                continue
            if vw and not vw <= set(lib.norm(nm).split()):  # every flavour word must be on the card
                continue
            if not name_ok(name, nm, cover, drop) or re.search(r'assorted|variety|combo|mixed pack|pack of \d+ flavours', nm, re.I):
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
        hits = best_cards(rs, target, x['b'], x.get('v'), x['nm'])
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
        sn = short_name(q['q'])  # new-product queries carry long marketing tails; identity is checked again by label reading
        hits = best_cards(rs, sn, q['brand'], name=sn, cover=0.8, drop=MARKET)
        if hits:
            matches[k] = hits
            for h in hits:
                urls.append({'url': h['url'], 'platform': PLAT[h['site']], 'ids': [k]})
    json.dump(urls, open(os.path.join(S, 'new_urls.json'), 'w'), indent=0)
    json.dump(matches, open(os.path.join(S, 'new_matches.json'), 'w'), indent=1, ensure_ascii=False)
    print('searched', len(rows), '| matched', len(matches), '| urls', len(urls))


if __name__ == '__main__':
    {'catalog': catalog, 'new': new}[sys.argv[1]]()
