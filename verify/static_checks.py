"""Rule checks on products.json that need no network.

Run:  python3 verify/static_checks.py            -> verify/out/static_issues.csv + summary
      python3 verify/static_checks.py --strict   -> exit 1 if any 'error' (for CI / pre-add)

Each issue row: id, brand, name, check, severity, field, detail, likely_cause
"""
import csv, os, re, sys, statistics
from collections import Counter, defaultdict
from urllib.parse import urlparse, unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib

NEWS = ('tribuneindia', '5dariyanews', 'easternherald', 'theprint', 'economictimes', 'livemint', 'business-standard',
        'indiatimes', 'ndtv', 'hindustantimes', 'moneycontrol', 'financialexpress', 'thehindu', 'news')
THIRD_PARTY = ('pricehistory', 'quickcommercedata', 'desertcart', 'indiamart', 'gulfood', 'pricebefore', 'smartprix')
PLATFORM_DOMAINS = {'BigBasket': 'bigbasket.com', 'Zepto': 'zepto', 'Instamart': ('swiggy.com', 'instamart.in'), 'HealthKart': 'healthkart.com',
                    'Flipkart': 'flipkart.com', 'Amazon': 'amazon.', 'Nykaa': 'nykaa.com', '1mg': '1mg.com',
                    'Blinkit': 'blinkit.com', 'Smytten': 'smytten.com', 'MyFitness': 'myfitness.in', 'LBB': 'lbb.in',
                    'KindLife': 'kindlife.in', 'Nutrabay': 'nutrabay.com', 'Amul shop': 'amul.com'}


def run(d):
    issues = []

    def add(x, check, sev, field, detail, cause):
        issues.append(dict(id=x['id'], brand=x['b'], name=x['nm'], check=check, severity=sev, field=field,
                           detail=detail, likely_cause=cause))

    url_owner = defaultdict(set)
    for x in d:
        for o in x.get('offs') or []:
            url_owner[o['url'].split('?')[0].rstrip('/')].add(x['id'])

    for x in d:
        n = x.get('n') or {}
        pro, kcal, carb, fat = (n.get(k) for k in ('pro', 'kcal', 'carb', 'fat'))
        sug, asug, sfat, fib = (n.get(k) for k in ('sug', 'asug', 'sfat', 'fib'))
        title = f"{x['b']} {x['nm']} {x.get('v') or ''}"

        # ---------- nutrition ----------
        if x.get('ok'):
            if pro is None or kcal is None:
                add(x, 'N0_core_missing', 'error', 'n', 'marked ok but protein or kcal missing', 'incomplete extraction')
            if None not in (pro, carb, fat, kcal) and kcal > 0:
                calc = 4 * pro + 4 * carb + 9 * fat
                diff = (kcal - calc) / kcal
                polyol_hint = re.search(r'maltitol|erythritol|sorbitol|polyol|xylitol|isomalt|allulose|sucralose|stevia|glycerine|glycerin|inulin|fos|fibre|fiber', (x.get('sw') or '') + ' ' + (x.get('cl') or ''), re.I)
                if abs(diff) > 0.15 and abs(kcal - calc) > 25:
                    if diff < 0 and polyol_hint:
                        add(x, 'N1_atwater', 'info', 'kcal', f'kcal {kcal} vs 4P+4C+9F {calc:.0f} ({diff:+.0%}); sweeteners/fibre counted in carbs explain this',
                            'label counts polyols/fibre inside carbs (usually not a mistake)')
                    else:
                        add(x, 'N1_atwater', 'error' if abs(diff) > 0.25 else 'warn', 'kcal',
                            f'kcal {kcal} vs 4P+4C+9F {calc:.0f} ({diff:+.0%})',
                            'kcal or a macro mis-read, or values mixed from two labels / per-serving vs per-100 mix')
            g = x.get('u') == 'g'
            tot = sum(v for v in (pro, carb, fat) if v)
            if g and tot > 105:
                add(x, 'N2_mass', 'error', 'n', f'protein+carbs+fat = {tot:.1f} g per 100 g', 'per-serving values scaled with wrong serving size')
            if sug is not None and carb is not None and sug > carb + 0.5:
                add(x, 'N3_sugar_gt_carb', 'error', 'sug', f'sugar {sug} > carbs {carb}', 'field mix-up or mis-read')
            if asug is not None and sug is not None and asug > sug + 0.5:
                add(x, 'N3_addsug_gt_sug', 'error', 'asug', f'added sugar {asug} > total sugar {sug}', 'field mix-up or mis-read')
            if sfat is not None and fat is not None and sfat > fat + 0.3:
                add(x, 'N3_sfat_gt_fat', 'error', 'sfat', f'sat fat {sfat} > fat {fat}', 'field mix-up or mis-read')
            if sfat is not None and fat and fat > 5 and sfat / fat > 0.9 and not re.search(r'coconut|ghee|butter|cocoa butter|palm', (x.get('cl') or '') + title, re.I):
                add(x, 'N3_sfat_share', 'warn', 'sfat', f'sat fat {sfat} is {sfat / fat:.0%} of fat {fat}', 'possible mis-read (check label)')
            if pro is not None and (pro <= 0 or pro > 95):
                add(x, 'N4_protein_range', 'error', 'pro', f'protein {pro} g/100', 'mis-read')
            if kcal is not None and (kcal < 5 or kcal > 900):
                add(x, 'N4_kcal_range', 'error', 'kcal', f'kcal {kcal}/100', 'mis-read or kJ taken as kcal')
            if not x.get('sv'):
                add(x, 'N5_serving', 'warn', 'sv', 'no serving size', 'not captured')
            # protein claim in the name, e.g. "20g Protein"
            m = re.search(r'(\d+(?:\.\d+)?)\s*g(?:m|ms|rams?)?\s*(?:of\s*)?protein', title, re.I)
            if m and pro:
                claim = float(m.group(1))
                sv = x.get('sv') or 0
                per_sv = pro * sv / 100 if sv else None
                packs = lib.sizes_in(title + ' ' + ' '.join(o['url'] for o in x.get('offs') or []))
                fits = []
                if per_sv:
                    fits.append(per_sv)
                fits += [pro * s / 100 for s in packs]
                is_size = abs(claim - sv) < 0.5 or any(abs(claim - s) < 0.5 for s in packs) or re.search(r'\d+\s*g(?:m|ms|rams?)?\s*protein\s*bar', title, re.I) and abs(claim - sv) < 0.5
                if not is_size and not any(abs(f - claim) <= max(1.0, 0.12 * claim) for f in fits):
                    add(x, 'N6_claim', 'warn', 'pro', f'name claims {claim:g} g protein; per serving ({sv:g}) = {per_sv if per_sv is None else round(per_sv, 1)}; per pack options {[round(f, 1) for f in fits[1:]]}',
                        'serving size wrong, values from another pack/flavour, or claim is per multi-serve pack')
        else:
            add(x, 'M1_no_nutrition', 'info', 'n', 'no usable nutrition (not shown in rankings)', 'label not found when product was added')

        # ---------- prices ----------
        offs = x.get('offs') or []
        pers = [o['per'] for o in offs]
        for o in offs:
            dom = urlparse(o['url']).netloc.lower()
            if o['p'] == 'Brand site' and any(k in dom for k in NEWS):
                add(x, 'P0_price_from_news', 'error', 'offs', f"price Rs{o['pr']} from a news site {dom}", 'launch article price used as a shop listing')
            if any(k in dom for k in THIRD_PARTY):
                add(x, 'P0_third_party_source', 'error', 'offs', f"{o['p']} price comes from {dom}, a tracker/aggregator, not the shop", 'price copied from a price-tracker or data site instead of the live shop page')
                continue
            want = PLATFORM_DOMAINS.get(o['p'])
            if want and not any(w_ in dom for w_ in ((want,) if isinstance(want, str) else want)):
                add(x, 'P0_platform_domain', 'warn', 'offs', f"platform '{o['p']}' but URL is {dom}", 'label copied from another offer')
            if o.get('mrp') and o['pr'] > o['mrp'] + 0.5:
                add(x, 'P1_price_gt_mrp', 'error', 'offs', f"{o['p']}: price {o['pr']} > MRP {o['mrp']}", 'MRP and price swapped, or MRP of a smaller pack')
            if o.get('mrp') and o['pr'] < 0.5 * o['mrp']:
                add(x, 'P2_deep_discount', 'warn', 'offs', f"{o['p']}: price {o['pr']} is {1 - o['pr'] / o['mrp']:.0%} below MRP {o['mrp']}", 'limited-time offer, wrong MRP, or price of a smaller pack')
            # size mentioned in the listing URL vs stored size
            us = lib.sizes_in(unquote(o['url']).lower())
            if us and o.get('sz') and not any(abs(s - o['sz']) / o['sz'] < 0.06 for s in us):
                mult = re.search(r'pack[- ]of[- ](\d+)|(\d+)[- ]x[- ]\d', o['url'], re.I)
                k = int(next(g for g in mult.groups() if g)) if mult else 1
                if not any(abs(s * k - o['sz']) / o['sz'] < 0.06 for s in us):
                    add(x, 'P3_size_vs_url', 'warn', 'offs', f"{o['p']}: stored size {o['sz']:g} but URL says {us}", 'pack size mismatch (multipack vs single)')
        if len(pers) > 1 and max(pers) / min(pers) > 2.2:
            add(x, 'P4_offer_spread', 'warn', 'offs', f'Rs/100 ranges {min(pers):.0f}-{max(pers):.0f} across offers', 'one offer has wrong size or is a multipack/single mix-up')
        # same URL used by several different products
        for o in offs:
            owners = url_owner[o['url'].split('?')[0].rstrip('/')]
            if len(owners) > 1:
                add(x, 'L2_shared_url', 'info', 'offs', f"{o['p']} URL also used by {sorted(owners - {x['id']})}", 'one listing reused for several variants (check flavour/size)')
        # flavour words in the URL that are not in the product name
        tnorm = set(lib.norm(title).split())
        for o in offs + [w for w in x.get('w') or [] if w.get('k') == 'link']:
            u = lib.norm(unquote(urlparse(o['url']).path))
            words = set(u.split())
            extra = [f for f in lib.FLAVOURS if f in words and f not in tnorm and not (f == 'choco' and 'chocolate' in tnorm) and not (f == 'chocolate' and 'choco' in tnorm)
                     and f not in ('milk', 'cream', 'mixed', 'natural', 'original', 'classic', 'dark', 'white', 'oats', 'butter', 'crunchy', 'smooth', 'creamy', 'plain', 'date', 'cookie', 'cookies')]
            if len(extra) >= 1:
                add(x, 'L1_flavour_vs_url', 'warn', 'offs' if o in offs else 'w', f"{o['p']} URL mentions {extra} not in product name", 'link points at another flavour/variant')
    return issues


def main():
    d = lib.load()
    issues = run(d)
    os.makedirs(os.path.join(lib.ROOT, 'verify', 'out'), exist_ok=True)
    out = os.path.join(lib.ROOT, 'verify', 'out', 'static_issues.csv')
    with open(out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['id', 'brand', 'name', 'check', 'severity', 'field', 'detail', 'likely_cause'])
        w.writeheader()
        w.writerows(issues)
    c = Counter((i['check'], i['severity']) for i in issues)
    for (k, s), v in sorted(c.items()):
        print(f'{k:22s} {s:6s} {v}')
    print('products with any error:', len({i['id'] for i in issues if i['severity'] == 'error'}),
          '| any warn:', len({i['id'] for i in issues if i['severity'] == 'warn'}))
    # derived fields must reproduce
    import copy
    dd = copy.deepcopy(d)
    ch = [c for c in lib.recompute(dd) if not (c[1] == 'c10' and c[2] is not None and c[3] is not None and abs(c[2] - c[3]) <= 0.011)]
    print('derived-field mismatches:', len(ch), ch[:5])
    if '--strict' in sys.argv and any(i['severity'] == 'error' for i in issues):
        sys.exit(1)


if __name__ == '__main__':
    main()
