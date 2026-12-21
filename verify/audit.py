"""Database sweeps: compare every product with its category, its brand's other products and its own offers.

static_checks.py looks at one product at a time. This adds the checks that need the rest of the catalogue,
which is how wrong-pack prices (a1017 Epigamia Turbo at Rs 11 per 10 g protein) and copied labels show up.
No network.

    python3 verify/audit.py            -> verify/out/audit.csv (one row per finding) + summary
    python3 verify/audit.py --ids a1,a2

Severity: error = almost certainly wrong; warn = likely wrong, check the source; info = worth knowing.
Every row names the sweep (A1..A9) so a fix can be logged against it in fixes_log.csv.
"""
import csv, json, os, re, statistics, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib, static_checks

HERE = os.path.dirname(os.path.abspath(__file__))
PRICE_OK = os.path.join(HERE, 'data', 'fill', 'price_ok.json')
LEDGER = os.path.join(HERE, 'ledger.json')
DAIRY = re.compile(r'\b(milk|whey|casein|curd|yog(h)?urt|dahi|paneer|cheese|butter(?!\s*(nut|scotch))|ghee|cream|honey|egg|lactose|skimmed|dairy)\b', re.I)
NOT_DAIRY = re.compile(r'(peanut|almond|cashew|coconut|oat|soy|soya|plant|rice|cocoa|nut|seed|shea|vegan|kokum|mango|apple)\s+(milk|butter|cream|cheese)|'
                       r'butter\s*nut|butternut|cream\s*of|creamery|(dairy|milk|lactose|egg)[- ]free|non[- ]dairy|no\s+(milk|dairy|lactose)|'
                       r'free\s+from\s+(dairy|milk|lactose)|(contains\s+)?no\s+(animal|dairy)', re.I)
ADDED = re.compile(r'(?<!no )(?<!without )(?<!no white sugar, )\b(honey|date syrup|jaggery|gur|liquid glucose|glucose syrup|brown rice syrup|invert sugar|corn syrup|cane sugar)\b', re.I)
WHEAT = re.compile(r'\b(wheat|atta|maida|semolina|sooji|suji|barley|rye)\b', re.I)


def med(v):
    return statistics.median(v) if v else None


def mad_z(v, m, mad):
    return 0 if not mad else 0.6745 * (v - m) / mad


def norm_line(x):
    """The product line without flavour words, to group a brand's flavours of one product."""
    t = set(lib.norm(f"{x['nm']}").split()) - set(lib.FLAVOURS) - {'flavour', 'flavor', 'with', 'and', 'of', 'the', 'g', 'gm'}
    return ' '.join(sorted(w for w in t if not w.isdigit()))


TYPES = ['makhana', 'chana', 'peanut', 'soya', 'seed', 'almond', 'edamame', 'popcorn', 'puff', 'chips', 'crisps', 'nachos',
         'namkeen', 'mixture', 'bhujia', 'khakhra', 'cookie', 'wafer', 'biscuit', 'rusk', 'brownie', 'bites', 'bar', 'lassi',
         'buttermilk', 'chaas', 'curd', 'dahi', 'skyr', 'yogurt', 'yoghurt', 'shake', 'coffee', 'milk', 'paneer', 'tofu', 'atta',
         'flour', 'bread', 'pasta', 'macaroni', 'noodles', 'batter', 'oats', 'muesli', 'granola', 'flakes', 'kulfi',
         'ice cream', 'icecream', 'jerky', 'chicken', 'water', 'spread', 'butter']


def ptype(x):
    """the kind of product inside a category (chana vs makhana), so cheap staples are compared with their own kind"""
    t = ' ' + lib.norm(f"{x['nm']} {x.get('v') or ''}") + ' '
    for w in TYPES:
        if re.search(r'\b' + w + r's?\b', t):
            return w
    return ''


def run(d, ids=None):
    out = []
    price_ok = json.load(open(PRICE_OK)) if os.path.exists(PRICE_OK) else {}
    tag_ok_path = os.path.join(HERE, 'data', 'fill', 'tag_ok.json')
    tag_ok = json.load(open(tag_ok_path)) if os.path.exists(tag_ok_path) else {}  # reviewed: the tag is right
    ledger = json.load(open(LEDGER)) if os.path.exists(LEDGER) else {}

    def add(x, sweep, sev, detail, cause=''):
        if ids and x['id'] not in ids:
            return
        out.append(dict(id=x['id'], brand=x['b'], name=x['nm'], variant=x.get('v') or '', cat=x['c'], sweep=sweep,
                        severity=sev, detail=detail, likely_cause=cause))

    # ---------- per-category baselines (price and MRP per 100 g/ml, by unit) ----------
    per_c, mrp_c = defaultdict(list), defaultdict(list)
    for x in d:
        for o in x.get('offs') or []:
            for k in ((x['c'], x['u']), (x['c'], x['u'], ptype(x))):
                per_c[k].append(o['per'])
                if o.get('mrp') and o.get('sz'):
                    mrp_c[k].append(o['mrp'] / o['sz'] * 100)
    per_m = {k: med(v) for k, v in per_c.items() if len(v) >= 5}
    mrp_m = {k: med(v) for k, v in mrp_c.items() if len(v) >= 5}

    def base_key(x, table):
        k = (x['c'], x['u'], ptype(x))
        return k if k[2] and k in table else (x['c'], x['u'])

    # brand family inside a category: same brand, same category, same unit
    fam = defaultdict(list)
    for x in d:
        for o in x.get('offs') or []:
            base = (o['mrp'] if o.get('mrp') else o['pr']) / o['sz'] * 100
            fam[(x['b'].lower(), x['c'], x['u'], ptype(x))].append((x['id'], base))

    for x in d:
        key = base_key(x, per_m)
        grp = f"{x['c']}" + (f" ({key[2]})" if len(key) == 3 else '')
        offs = x.get('offs') or []
        # A1 price per 100 vs similar products
        for o in offs:
            m = per_m.get(key)
            if m and x['id'] not in price_ok:
                r = o['per'] / m
                if r < 1 / 3 or r > 3:
                    add(x, 'A1_price_vs_category', 'error' if (r < 1 / 5 or r > 5) else 'warn',
                        f"{o['p']} Rs{o['pr']:g} for {o['sz']:g}{x['u']} = Rs{o['per']:.0f}/100, {r:.2f}x the {grp} median Rs{m:.0f}",
                        'price of another pack size, or wrong pack size stored')
            # A2 MRP per 100 vs category
            mm = mrp_m.get(base_key(x, mrp_m))
            if mm and o.get('mrp') and o.get('sz') and x['id'] not in price_ok:
                r = o['mrp'] / o['sz'] * 100 / mm
                if r < 1 / 3 or r > 3:
                    add(x, 'A2_mrp_vs_category', 'error' if (r < 1 / 5 or r > 5) else 'warn',
                        f"{o['p']} MRP Rs{o['mrp']:g} for {o['sz']:g}{x['u']} = Rs{o['mrp'] / o['sz'] * 100:.0f}/100, {r:.2f}x the {grp} MRP median Rs{mm:.0f}",
                        'MRP of another pack size, or wrong pack size stored')
        # A3 brand family
        f = fam[(x['b'].lower(), x['c'], x['u'], ptype(x))]
        others = [b for i, b in f if i != x['id']]
        if len({i for i, _ in f}) >= 3 and others:
            m = med(others)
            for o in offs:
                base = (o['mrp'] if o.get('mrp') else o['pr']) / o['sz'] * 100
                r = base / m
                if r < 0.4 or r > 2.5:
                    add(x, 'A3_brand_family', 'error' if (r < 0.25 or r > 4) else 'warn',
                        f"{o['p']} {'MRP' if o.get('mrp') else 'price'} Rs{base:.0f}/100 is {r:.2f}x the median of {len(others)} other {x['b']} {x['c']} offers (Rs{m:.0f}/100)",
                        'pack size or price from another pack of the same brand')
        # A4 same pack size on two shops must carry the same MRP
        for i, a in enumerate(offs):
            for b in offs[i + 1:]:
                if a.get('mrp') and b.get('mrp') and a.get('sz') and b.get('sz') and abs(a['sz'] - b['sz']) / a['sz'] < 0.03:
                    r = max(a['mrp'], b['mrp']) / min(a['mrp'], b['mrp'])
                    if r > 1.12:
                        add(x, 'A4_mrp_across_shops', 'warn',
                            f"same {a['sz']:g}{x['u']} pack: {a['p']} MRP Rs{a['mrp']:g} vs {b['p']} MRP Rs{b['mrp']:g}",
                            'one shop lists another pack/flavour, or an old MRP')
        # A5 pack size plausibility
        for o in offs:
            if x.get('sv') and o.get('sz') and o['sz'] + 0.5 < x['sv'] and x['u'] != 'pack':
                add(x, 'A5_pack_smaller_than_serving', 'error', f"{o['p']} pack {o['sz']:g}{x['u']} < serving {x['sv']:g}",
                    'serving size or pack size wrong')
        name_sizes = lib.sizes_in(f"{x['nm']} {x.get('v') or ''}")
        if name_sizes and offs:
            for o in offs:
                if not any(abs(s - o['sz']) / o['sz'] < 0.06 or (o['sz'] / s).is_integer() for s in name_sizes if s):
                    # protein claims ("20g Protein") are excluded by SIZE_RE; what is left is a pack size in the name
                    add(x, 'A5_size_vs_name', 'warn', f"name says {name_sizes}, {o['p']} offer stored as {o['sz']:g}{x['u']}",
                        'offer is another pack size than the product name')
        # A6 offers vs each other
        pers = [o['per'] for o in offs]
        if len(pers) > 1 and max(pers) / min(pers) > 1.8:
            spread = ', '.join('%s %.0f' % (o['p'], o['per']) for o in offs)
            add(x, 'A6_offer_spread', 'warn', f"Rs/100 across offers: {spread}",
                'one offer is another pack size, a multipack, or a stale price')
        # A7 unverified price: no offer was confirmed on a live page
        L = ledger.get(x['id'])
        if offs and L:
            ok = [o for o in L.get('offers', []) if o.get('status') in ('price_ok', 'price_changed') and o.get('in_stock') is not False]
            live = {o['platform'] for o in ok}
            if not live:
                add(x, 'A7_price_never_confirmed', 'warn', 'no offer was confirmed on a live shop page: ' +
                    ', '.join(sorted({o.get('platform') + ':' + (o.get('status') or '?') for o in L.get('offers', [])})),
                    'page blocked bots (BigBasket) or not fetched')
    # ---------- nutrition ----------
    stats = defaultdict(lambda: defaultdict(list))
    for x in d:
        if x.get('ok'):
            for k in ('pro', 'kcal', 'fat', 'carb'):
                if x['n'].get(k) is not None:
                    stats[(x['c'], x['u'])][k].append(x['n'][k])
    base = {c: {k: (med(v), med([abs(a - med(v)) for a in v])) for k, v in s.items() if len(v) >= 8} for c, s in stats.items()}
    lines = defaultdict(list)
    same_n = defaultdict(list)
    for x in d:
        if not x.get('ok'):
            continue
        n = x['n']
        for k, (m, mad) in base.get((x['c'], x['u']), {}).items():
            if n.get(k) is not None:
                z = mad_z(n[k], m, mad)
                if abs(z) > 5:
                    add(x, 'A8_nutrient_vs_category', 'info', f"{k} {n[k]:g} per 100 vs {x['c']} median {m:g} (robust z {z:+.1f})",
                        'per-serving vs per-100 mix, wrong column, or genuinely unusual')
        lines[(x['b'].lower(), x['c'], norm_line(x))].append(x)
        same_n[tuple(n.get(k) for k in ('pro', 'kcal', 'carb', 'sug', 'fat', 'sfat'))].append(x)
    # A9 flavours of one line: protein should be close
    for (b, c, ln), xs in lines.items():
        if len(xs) < 3:
            continue
        m = med([x['n']['pro'] for x in xs])
        for x in xs:
            r = x['n']['pro'] / m if m else 1
            if r < 0.7 or r > 1.4:
                add(x, 'A9_flavour_vs_line', 'warn', f"protein {x['n']['pro']:g} vs {m:g} median of {len(xs)} {x['b']} flavours of '{ln}'",
                    'values from another product line, or this flavour really differs (check label)')
    # A9b identical full nutrition across different brands / lines
    for k, xs in same_n.items():
        if len(xs) < 2 or k[0] is None or k[1] is None or sum(v is not None for v in k) < 5:
            continue
        brands = {x['b'].lower() for x in xs}
        cats = {x['c'] for x in xs}
        if len(brands) > 1 or len(cats) > 1:
            for x in xs:
                add(x, 'A9_same_label_elsewhere', 'warn', f"identical nutrition to {[y['id'] for y in xs if y is not x][:6]} ({', '.join(sorted(brands))})",
                    'label copied from another product')
    # ---------- tags, units, duplicates ----------
    seen = defaultdict(list)
    for x in d:
        title = f"{x['b']} {x['nm']} {x.get('v') or ''}"
        tg = set(x.get('tg') or [])
        ing = f"{x.get('ps') or ''} {x.get('cl') or ''} {title}"
        dairy = DAIRY.search(NOT_DAIRY.sub(' ', ing))  # drop "cocoa butter", "lactose-free" etc. first
        if 'vegan' in tg and ('whey' in tg or dairy) and x['id'] not in tag_ok:
            hit = dairy.group(0) if dairy else 'whey tag'
            add(x, 'A10_vegan_vs_ingredients', 'warn', f"tagged vegan but mentions '{hit}'", 'tag inferred from a plant-protein claim')
        n = x.get('n') or {}
        if 'sugar-free' in tg and (n.get('sug') is None or n['sug'] > 0.5):
            add(x, 'A10_sugarfree_vs_sugar', 'error', f"tagged sugar-free but label sugar {n.get('sug')} g/100 (FSSAI: max 0.5 g)",
                'tag given for a sugar substitute (maltitol), not for sugar-free')
        if 'no added sugar' in tg and (n.get('asug') or 0) > 0.5:
            add(x, 'A10_nas_vs_added_sugar', 'error', f"tagged no added sugar but label added sugar {n['asug']:g} g/100", 'tag or added-sugar value wrong')
        sweet = ADDED.search(f"{x.get('ps') or ''} {x.get('cl') or ''} {x.get('sw') or ''}")
        if 'no added sugar' in tg and sweet and x['id'] not in tag_ok:
            add(x, 'A10_nas_vs_ingredients', 'error', f"tagged no added sugar but ingredients include '{sweet.group(0)}'",
                'label prints 0 g added sugar although honey/syrups/jaggery are added sugars (FSSAI)')
        if 'keto' in tg and (n.get('carb') or 0) > 20:
            add(x, 'A10_keto_vs_carbs', 'info', f"tagged keto with carbs {n['carb']:g} g/100", 'brand claim; check net carbs')
        wh = WHEAT.search(f"{x.get('ps') or ''} {title}")
        if 'gluten-free' in tg and wh and x['id'] not in tag_ok:
            add(x, 'A10_glutenfree_vs_wheat', 'warn', f"tagged gluten-free but mentions '{wh.group(0)}'", 'tag wrong')
        if x['u'] == 'ml' and x.get('fm') in ('bar', 'cookie', 'wafer', 'bag', 'block', 'loaf', 'bites'):
            add(x, 'A11_unit_vs_form', 'warn', f"unit ml but form {x['fm']}", 'unit wrong')
        if x['u'] == 'g' and x['c'] in ('Protein water',) :
            add(x, 'A11_unit_vs_form', 'info', 'protein water stored per 100 g', 'check unit')
        seen[(lib.norm(x['b']), lib.norm(x['nm']), lib.norm(x.get('v') or ''))].append(x)
    for k, xs in seen.items():
        if len(xs) > 1:
            for x in xs:
                add(x, 'A12_duplicate_name', 'warn', f"same brand, name and variant as {[y['id'] for y in xs if y is not x]}",
                    'duplicate record, or two pack sizes that need telling apart in the name')
    return out


def main():
    d = lib.load()
    ids = None
    if '--ids' in sys.argv:
        ids = set(sys.argv[sys.argv.index('--ids') + 1].split(','))
    rows = run(d, ids)
    # the single-product rule checks too, so this file is the complete list
    for i in static_checks.run(d):
        if ids and i['id'] not in ids:
            continue
        if i['severity'] == 'info':
            continue
        if i['check'] == 'N6_claim':  # a claim per 100 g ("30g Protein" peanut butter) is fine
            m = re.search(r'name claims ([\d.]+) g', i['detail'])
            pro = (next(y for y in d if y['id'] == i['id']).get('n') or {}).get('pro')
            if m and pro and abs(float(m.group(1)) - pro) <= max(1.0, 0.12 * float(m.group(1))):
                continue
        x = next(y for y in d if y['id'] == i['id'])
        rows.append(dict(id=i['id'], brand=i['brand'], name=i['name'], variant=x.get('v') or '', cat=x['c'], sweep=i['check'],
                         severity=i['severity'], detail=i['detail'], likely_cause=i['likely_cause']))
    os.makedirs(os.path.join(HERE, 'out'), exist_ok=True)
    path = os.path.join(HERE, 'out', 'audit.csv')
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['id', 'brand', 'name', 'variant', 'cat', 'sweep', 'severity', 'detail', 'likely_cause'])
        w.writeheader(); w.writerows(rows)
    c = Counter((r['sweep'], r['severity']) for r in rows)
    for (k, s), v in sorted(c.items()):
        print(f'{k:32s} {s:6s} {v}')
    print('products with any error:', len({r['id'] for r in rows if r['severity'] == 'error'}),
          '| any warn:', len({r['id'] for r in rows if r['severity'] == 'warn'}), '| ->', os.path.relpath(path, lib.ROOT))


if __name__ == '__main__':
    main()
