"""Shared helpers for verifying products.json.

Derived fields (reverse-engineered from the live data and checked to reproduce
all 1,396 rows exactly on 2026-12-20):
  offer.per = pr / sz * 100                     (Rs per 100 g or 100 ml)
  offs      sorted by per, cheapest first
  ppu       = offs[0].per
  dens      = n.pro / n.kcal * 100              (g protein per 100 kcal)
  c10       = ppu / n.pro * 10                  (Rs per 10 g protein)
  prem      = c10 / median(c10 of same category 'c')
  sc        = round(min(60, 4.8 * dens) + P),  P = clamp(40 * log10(40 / c), 0, 40)
              c = c10, or the category median c10 when est is true (no price)
"""
import json, math, os, re, statistics
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRODUCTS = os.path.join(ROOT, 'products.json')


def load(path=PRODUCTS):
    with open(path) as f:
        return json.load(f)


def save(d, path=PRODUCTS):
    """Write in the site's layout: one product per line."""
    with open(path, 'w') as f:
        f.write('[\n' + ',\n'.join(json.dumps(x, ensure_ascii=False, separators=(',', ':')) for x in d) + '\n]\n')


def r2(v):
    return None if v is None else round(v, 2)


def price_part(c):
    return 0 if not c else max(0, min(40, 40 * math.log10(40 / c)))


def recompute(d):
    """Recompute every derived field in place. Returns list of (id, field, old, new)."""
    changes = []

    def setf(x, k, v):
        old = x.get(k)
        if v is None:
            if k in x:
                del x[k]
                changes.append((x['id'], k, old, None))
            return
        if old is None or (isinstance(v, float) and abs((old or 0) - v) > 0.005) or (not isinstance(v, float) and old != v):
            changes.append((x['id'], k, old, v))
        x[k] = v

    for x in d:
        offs = x.get('offs') or []
        for o in offs:
            if o.get('pr') and o.get('sz'):
                o['per'] = r2(o['pr'] / o['sz'] * 100)
        offs.sort(key=lambda o: o['per'])
        if offs:
            x['offs'] = offs
        elif 'offs' in x:
            del x['offs']
        n = x.get('n') or {}
        ok = bool(x.get('ok')) and n.get('pro') and n.get('kcal')
        setf(x, 'ppu', r2(offs[0]['per']) if offs else None)
        setf(x, 'dens', r2(n['pro'] / n['kcal'] * 100) if ok else None)
        setf(x, 'c10', r2(x['ppu'] / n['pro'] * 10) if ok and x.get('ppu') else None)
    med = defaultdict(list)
    for x in d:
        if x.get('c10'):
            med[x['c']].append(x['c10'])
    cnt = {k: len(v) for k, v in med.items()}
    med = {k: statistics.median(v) for k, v in med.items()}
    for x in d:
        # a category with a single priced product gets no premium figure
        setf(x, 'prem', r2(x['c10'] / med[x['c']]) if x.get('c10') and cnt[x['c']] > 1 else None)
        if x.get('dens') is not None:
            c = x.get('c10') or (med.get(x['c']) if x.get('est') else None)
            setf(x, 'sc', round(min(60, 4.8 * x['dens']) + price_part(c)))
        else:
            setf(x, 'sc', None)
    return changes


SIZE_RE = re.compile(r'(\d+(?:\.\d+)?)\s*-?\s*(kg|g|gm|gms|grams?|ml|l|ltr|litre)\b(?!\s*(?:of\s+|[a-z]+\s+)?(?:protein|fib|sugar|carb|fat|whey))', re.I)
MULTI_RE = re.compile(r'(?:pack\s*of\s*|combo\s*of\s*|set\s*of\s*)(\d+)|(\d+)\s*(?:x|\*)\s*(\d+(?:\.\d+)?)\s*(g|gm|ml)\b|\b(\d+)\s*(?:pcs|pieces|bars|units|packs|sachets|cups|bottles|cans)\b', re.I)


def sizes_in(text):
    """All net sizes mentioned in text, in g or ml."""
    out = []
    t = (text or '').replace('-', ' ').replace('_', ' ')
    for m in SIZE_RE.finditer(t):
        v, u = float(m.group(1)), m.group(2).lower()
        if u in ('kg', 'l', 'ltr', 'litre'):
            v *= 1000
        out.append(v)
    return out


def norm(s):
    return re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).strip()


FLAVOURS = ['chocolate', 'choco', 'vanilla', 'strawberry', 'mango', 'coffee', 'mocha', 'peanut', 'almond', 'cranberry',
            'blueberry', 'banana', 'caramel', 'cookie', 'cookies', 'cream', 'orange', 'lemon', 'mint', 'pudina',
            'masala', 'peri', 'cheese', 'tomato', 'onion', 'salt', 'pepper', 'chilli', 'chili', 'jalapeno', 'tangy',
            'butter', 'honey', 'berry', 'berries', 'coconut', 'pista', 'kesar', 'elaichi', 'rose', 'fudge', 'brownie',
            'hazelnut', 'cinnamon', 'apple', 'fig', 'date', 'dates', 'raisin', 'oats', 'malai', 'tikka', 'schezwan',
            'manchurian', 'barbeque', 'bbq', 'cola', 'lychee', 'litchi', 'guava', 'pineapple', 'watermelon',
            'kiwi', 'mixed', 'unsweetened', 'sweetened', 'crunchy', 'creamy', 'smooth', 'plain', 'natural',
            'original', 'classic', 'dark', 'white', 'milk', 'cocoa', 'biscoff', 'tiramisu', 'pistachio', 'saffron']
