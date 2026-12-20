"""Try new listing pages (found by agents) for scored products that have no price.

    python3 verify/add_links.py add      # put the new URLs on the products as plain links (records them in data/links/added.json)
    python3 verify/fetch.py --ids <ids printed by 'add'> --max-age 0 --exclude bigbasket
    python3 verify/add_prices.py --apply # links that pass every price rule become offers
    python3 verify/add_links.py prune    # remove the new links that did NOT become offers (nothing unchecked stays on the site)

Input: verify/data/links/result*.json  [{id, urls:[{platform, url, why}], note}]
"""
import glob, json, os, re, sys
from urllib.parse import urlparse, urlunparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib

D = os.path.join(lib.ROOT, 'verify', 'data', 'links')
ADDED = os.path.join(D, 'added.json')
PLAT = {'zepto': 'Zepto', 'amazon': 'Amazon', 'flipkart': 'Flipkart', '1mg': '1mg', 'healthkart': 'HealthKart', 'swiggy': 'Instamart',
        'instamart': 'Instamart', 'jiomart': 'JioMart', 'bigbasket': 'BigBasket', 'blinkit': 'Blinkit', 'pharmeasy': 'PharmEasy',
        'nykaa': 'Nykaa', 'smytten': 'Smytten'}
BAD = re.compile(r'pricehistory|quickcommercedata|desertcart|indiamart|/search|[?&](q|k|query|search)=|/s\?|/collections/?$|/category|/blog|/blogs/|/news', re.I)


def clean(u):
    p = urlparse(u.strip())
    host = p.netloc.lower()
    if 'amazon.' in host:
        m = re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})', p.path)
        return f'https://www.amazon.in/dp/{m.group(1)}' if m else None
    q = p.query if ('flipkart' in host and 'pid=' in p.query) else ''
    if 'flipkart' in host and q:
        q = '&'.join(x for x in q.split('&') if x.startswith('pid='))
    if 'muscleblaze' in host or 'healthkart' in host:
        q = '&'.join(x for x in p.query.split('&') if x.startswith('navKey='))
    if 'variant=' in p.query and 'shopify' not in host:
        q = '&'.join(x for x in p.query.split('&') if x.startswith('variant='))
    return urlunparse((p.scheme or 'https', host, p.path.rstrip('/'), '', q, ''))


def platform(u, given):
    h = urlparse(u).netloc.lower()
    return next((v for k, v in PLAT.items() if k in h), 'Brand site')


def add():
    d = lib.load()
    by = {x['id']: x for x in d}
    used = {o['url'] for x in d for o in x.get('offs') or []} | {w['url'] for x in d for w in x.get('w') or []}
    added, ids = [], []
    for f in sorted(glob.glob(os.path.join(D, 'result*.json'))):
        for r in json.load(open(f)):
            x = by.get(r['id'])
            if not x or not x.get('ok') or x.get('c10'):
                continue
            for e in r.get('urls') or []:
                u = clean(e.get('url') or '')
                if not u or BAD.search(u) or u in used:
                    continue
                x.setdefault('w', []).append({'p': platform(u, e.get('platform')), 'url': u, 'k': 'link'})
                used.add(u); added.append({'id': x['id'], 'url': u}); ids.append(x['id'])
    lib.save(d)
    json.dump(added, open(ADDED, 'w'), indent=1)
    print('new links:', len(added), 'on', len(set(ids)), 'products')
    print(','.join(sorted(set(ids))))


def prune():
    d = lib.load()
    added = json.load(open(ADDED))
    keep_off = {(x['id'], o['url']) for x in d for o in x.get('offs') or []}
    drop = {(a['id'], a['url']) for a in added if (a['id'], a['url']) not in keep_off}
    n = 0
    for x in d:
        if x.get('w'):
            before = len(x['w'])
            x['w'] = [w for w in x['w'] if (x['id'], w['url']) not in drop]
            n += before - len(x['w'])
            if not x['w']:
                x.pop('w')
    lib.save(d)
    print('removed unpriced new links:', n, '| new links that became offers:', len(added) - len(drop))


if __name__ == '__main__':
    {'add': add, 'prune': prune}[sys.argv[1]]()
