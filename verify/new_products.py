"""Turn the raw search-result names collected during the photo run into a clean list of candidate NEW products.

    .venv/bin/python verify/new_products.py [path/to/unmatched*.csv ...]

Input : tools/photos/out/unmatched*.csv from the lean-index workspace (site, query, name, img, raw_card_text);
        names are shop search-result cards, often with ratings, repeated text and marketing tails.
Output: verify/new_products.csv  one row per candidate product (merged across sites), with
        status = candidate (in scope, not in products.json) | in_catalog (looks like an existing product) and
        tier   = 1 protein claim on the pack name | 2 naturally protein-rich food without a claim.
        verify/data/new_products_dropped.csv  every dropped name with the reason (for audit).

Scope (mirrors products.json): foods in the site's 16 categories that make a protein claim, or are protein foods by
nature (paneer, tofu, soya, Greek yogurt/skyr, meat snacks, roasted chana, makhana, peanut butter).
Out of scope: protein powders and supplements, capsules/tablets, ready meals, baby food, non-food.
Nothing here goes live: candidates still need a verified label, price and link before they enter products.json.
"""
import csv, glob, json, os, re, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib
import reconcile as R
from rapidfuzz import fuzz

SRC = '/Users/anshul/Documents/lean-index/tools/photos/out/unmatched*.csv'
OUT = os.path.join(lib.ROOT, 'verify', 'new_products.csv')
DROP = os.path.join(lib.ROOT, 'verify', 'data', 'new_products_dropped.csv')

# ---------- 1. clean a search-card name ----------
CUTS = [r'\s\d(?:\.\d)?\s?\(\d[\d,]*\)',            # flipkart "4.4(3,583)"
        r'\s\d\.\d+\s*Ratings',                        # flipkart "4.331 Ratings&3 Reviews"
        r'\s\d\.\d\s\d\.\d out of 5 stars', r'\sout of 5 stars', r'\s\d+K?\+? bought in past month',
        r'\sPrice, product page', r'\s(?:Add )?to Wishlist', r'\s₹', r'\sBank$', r'\sADD\b', r'\sSponsored']


def clean_name(site, name):
    s = re.sub(r'\s+', ' ', name or '').strip()
    for c in CUTS:
        m = re.search(c, s)
        if m:
            s = s[:m.start()]
    # repeated text: "<name> <category> <name truncated>..." or "<name> <name>"
    head = s[:22]
    k = s.find(head, 10) if len(head) >= 12 else -1
    size_tail = ''
    if k > 0:
        rest = s[k:]
        m = re.search(r'\.\.\.\s*(.*)$', rest)
        size_tail = m.group(1) if m else ''
        s = s[:k]
    s = re.sub(r'\.\.\.$', '', s).strip(' |,-')
    if size_tail and not SIZE_RE.search(s):
        s += ' ' + size_tail
    return s.strip()


SIZE_RE = re.compile(r'(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)\s*(g|gm|gms|grams?|ml|kg|l|ltr)\b|(\d+(?:\.\d+)?)\s*(g|gm|gms|grams?|ml|kg|l|ltr|litre)\b', re.I)


def size_of(s):
    m = SIZE_RE.search(s or '')
    if not m:
        return ''
    if m.group(1):
        return f'{m.group(1)} x {m.group(2)} {m.group(3).lower()}'
    return f'{m.group(4)} {m.group(5).lower()}'


def prices(site, card):
    """(price, mrp) from blinkit/zepto cards; other sites' card prices are garbled"""
    if site not in ('blinkit', 'zepto'):
        return None, None
    ps = [int(x) for x in re.findall(r'₹\s?(\d{1,5})\b', card or '')]
    if not ps:
        return None, None
    return ps[0], (ps[1] if len(ps) > 1 and ps[1] > ps[0] else None)


# ---------- 2. scope ----------
NONFOOD = re.compile(r'\b(deodorant|shampoo|conditioner|soap|serum|lotion|face ?wash|sunscreen|moisturi[sz]er|hair|skin|lipstick|toothpaste|'
                     r'detergent|diaper|wipes|shaker|bottle(?! of)|sipper|t-?shirt|book|toy|kitchen|utensil|perfume|body wash|razor|sanitary|pads?|'
                     r'tampon|condom|pet food|dog|cat food|bird)\b', re.I)
SUPPL = re.compile(r'\b(powder|isolate|concentrate|mass gainer|weight gainer|gainer|creatine|bcaa|eaa|glutamine|pre-?workout|multivitamin|'
                   r'multi vitamin|fat burner|capsules?|caps\b|tablets?|tablet\(s\)|softgels?|effervescent|scoops?|servings|\d+(?:\.\d+)? ?lbs?|'
                   r'omega|fish oil|collagen|biotin|ashwagandha|electrolyte|ors\b|vitamin [a-z]\d*|calcium citrate|protein blend for|'
                   r'health drink|nutrition drink mix|horlicks|bournvita|boost\b|complan|ensure|pediasure|protinex|cerelac|baby|infant|toddler)\b', re.I)
READY_MEAL = re.compile(r'\b(shahi|butter masala|makhani|tikka masala|kadai|kadhai|curry|biryani|pulao|khichdi|dal makhani|rajma|chole|'
                        r'ready to eat meal|heat (?:and|&) eat|upma|poha|pongal|instant mix|gravy)\b', re.I)
FOOD_WORDS = r'bar|bars|cookie|cookies|wafer|chips|crisps|puffs|shake|milk|water|ice ?cream|muesli|oats|granola|cereal|flakes|peanut butter|butter|spread|' \
             r'brownie|laddoo?s?|ladoo|biscuits?|bread|pasta|noodles|ramen|yog(?:h)?urt|curd|dahi|lassi|skyr|paneer|tofu|tempeh|soya|chana|makhana|' \
             r'bhujia|namkeen|mixture|nachos|crackers|thins|khakhra|atta|flour|jerky|sausage|salami|nuggets|patties|kebab|momos|paratha|dosa|chakli|' \
             r'cake|pudding|dessert|kulfi|frozen|cheese|egg|eggs|bites|balls|clusters|trail mix|seeds|nuts|peanuts|almonds|coffee|latte|smoothie|drink'
FOOD = re.compile(r'\b(?:' + FOOD_WORDS + r')\b', re.I)
CLAIM = re.compile(r'protein|\bwhey\b', re.I)
CATS = [  # (category, regex) first match wins; order matters
    ('Protein water', r'protein water|whey water|clear whey drink'),
    ('Yogurt & skyr', r'greek yog|yog(?:h)?urt|skyr|hung curd|quark'),
    ('Paneer & tofu', r'paneer|tofu|tempeh|cottage cheese'),
    ('Peanut butter & spreads', r'peanut butter|almond butter|nut butter|cashew butter|\bspread\b'),
    ('Oats, muesli & cereal', r'\boats\b|muesli|granola|cereal|flakes|porridge|dalia'),
    ('Ice cream & desserts', r'ice ?cream(?! flavou?r)|kulfi(?! flavou?r)|frozen dessert|gelato'),
    ('Bars', r'(?<!yoga )\bbars?\b|protein block|energy balls|laddoo?s?|ladoo'),
    ('Wafers & cookies', r'wafer|cookie|biscuit|biskut|crackers?|rusk|khakhra'),
    ('Ice cream & desserts', r'pudding|dessert|brownie|cake\b|cheesecake'),
    ('Shakes', r'shake|smoothie|cold coffee|protein (?:coffee|latte)|\bkool\b|milk drink|protein drink'),
    ('Milk, lassi & curd', r'\bmilk\b|lassi|buttermilk|chaas|\bcurd\b|\bdahi\b'),
    ('Meat snacks', r'jerky|chicken|mutton|fish|prawn|salami|sausage|meat|\begg(?:s)?\b'),
    ('Soya & ready-to-cook', r'soya|soy chunks|soy granules|nuggets|patties|kebab|momos|seekh|keema|mock meat|plant[- ]based meat|chaap'),
    ('Makhana & roasted', r'makhana|fox ?nut|lotus seed|roasted chana|chana|roasted (?:peanuts?|soy|soybean|soyabean)|trail mix|seeds mix|peanuts?|seeds'),
    ('Chips & puffs', r'chips|crisps|puffs|nachos|thins|bhujia|namkeen|mixture|popcorn|sticks|chakli|murukku|bites'),
    ('Bars', r'\bbites\b'),
    ('Bread, atta & staples', r'bread|atta|flour|pasta|noodles|ramen|macaroni|spaghetti|penne|fusilli|vermicelli|paratha|roti|dosa|idli|besan|sattu|millet'),
]
CATS = [(c, re.compile(p, re.I)) for c, p in CATS]
INHERENT = re.compile(r'paneer|tofu|tempeh|soya|soy chunks|greek yog|skyr|hung curd|jerky|chicken|\beggs?\b|roasted chana|makhana|fox ?nut|'
                      r'peanut butter|nut butter', re.I)


def scope(n):
    """(category, tier, reason-if-dropped)"""
    if NONFOOD.search(n):
        return None, None, 'non-food'
    food = FOOD.search(n)
    if re.search(r'\bpowder\b|\bpremix\b|drink mix|shake mix|milk mix|\bsachets?\b|formula \d|meal replacement', n, re.I):
        return None, None, 'supplement/powder'
    if SUPPL.search(n) and not re.search(r'\b(bar|bars|cookies?|wafer|chips|puffs|ice ?cream|muesli|oats|brownie|bread|pasta|peanut butter)\b', n, re.I):
        return None, None, 'supplement/powder'
    body = re.sub(r'^yoga ?bars?\b', '', n, flags=re.I)          # brand name 'Yoga Bar' is not a bar
    body_nf = re.sub(r'cookies? (?:&|and|n) cream|ice ?cream|malai kulfi|kulfi|brownie|cake|cheesecake|milkshake flavou?r', ' ', body, flags=re.I)
    if re.search(r'whey protein|plant protein|yeast protein|soy protein|pea protein|protein isolate|isolate\b|gold standard|nitrotech|biozyme|per scoop|/ ?scoop|\bscoop', body, re.I) \
            and not re.search(r'\b(bars?|cookies?|wafers?|oats|muesli|granola|water|milkshake|shake|drink|smoothie|chips|puffs|bread|peanut butter|spread|crisps|bites|laddoos?|'
                              r'ice ?cream stick|milk)\b', body_nf, re.I):
        return None, None, 'supplement/powder'
    if re.search(r'\bsoup\b', n, re.I):
        return None, None, 'instant soup (powder)'
    if re.search(r'\b(chana dal|kabuli|rajma|moong dal|masoor|toor|urad|unpolished|whole moong|sabut)\b', n, re.I) and not re.search(r'roasted|namkeen|snack|jor|crunchy|puffs|chips|mixture', n, re.I):
        return None, None, 'raw pulse (cooking staple, not in catalog)'
    if re.search(r'^from\b|\bshop\b.*\.$|^visit\b|^brand:', n, re.I):
        return None, None, 'ad text, not a product'
    if re.search(r'\bdoda\b|\bdodi\b|ka phool|rennet|rannet|\bpizza\b|\bsauce\b|marinat|masala for|\bflavou?r(?:ed)? (?:noodles|ramen)|ramen|\bliver\b|curry cut|'
                 r'boneless|drumstick|\bwings\b|\bbreast\b|\bkeema\b|fresh chicken|raw chicken|\bmince\b|\begg(s)?\b(?! ?less)', n, re.I) and not CLAIM.search(n):
        return None, None, 'raw meat / eggs / not the protein food itself'
    if READY_MEAL.search(n) and not CLAIM.search(n):
        return None, None, 'ready meal'
    if CLAIM.search(n) and not food:
        return None, None, 'protein product but not a food form (likely powder)'
    cat = next((c for c, p in CATS if p.search(n)), None)
    if cat == 'Peanut butter & spreads' and re.search(r'biscuit|cookie|wafer|cracker|(?<!yoga )\bbars?\b|oats|muesli', n, re.I):
        cat = next((c for c, p in CATS if c != 'Peanut butter & spreads' and p.search(n)), None)
    if not cat:
        return None, None, 'not in a site category'
    if cat in ('Shakes', 'Milk, lassi & curd', 'Protein water') and not re.search(r'\d\s*(ml|l|ltr|litre)\b|ready to drink|\brtd\b|tetra|bottle|\bcan\b|\bcans\b', n, re.I):
        return None, None, 'drink without a liquid pack size (likely a powder mix)'
    if cat == 'Meat snacks' and not re.search(r'jerky|sausage|salami|snack|bites|chips|crisps|bar|stick|popcorn|nuggets|kebab|seekh|frankfurter|ham\b|bacon|pepperoni|cold cut', n, re.I):
        return None, None, 'meat that is not a ready snack'
    if CLAIM.search(n):
        return cat, 1, ''
    if INHERENT.search(n):
        return cat, 2, ''
    return None, None, 'no protein claim, not a protein food'


# ---------- 3. brand + identity ----------
STOP = set('the and with of for in a an by no added sugar sugarfree free high rich source protein g gm gms grams ml kg l ltr pack packs pcs pieces '
           'combo box x count each made from new healthy natural all real best india indian snack snacks gluten vegan veg vegetarian zero maida '
           'palm oil low fat calorie calories fiber fibre trans plant based whole wheat multigrain millet millets per bar bars serving servings '
           'flavour flavor flavoured flavored tasty delicious premium super ultra mini jar pouch tub cup bottle bottles can cans'.split())


def toks(s):
    s = lib.norm(re.sub(SIZE_RE, ' ', s or ''))
    return [t for t in s.split() if t not in STOP and not t.isdigit() and len(t) > 1]


GENERIC_FIRST = set('the a an i my fit healthy blue peanut organic pure natural true real super happy good daily green premium fresh desi '
                   'protein high nutri nutrition vanilla chocolate choco seed seeds go raw only big little royal golden mr mrs dr'.split())


def brand_of(name, query, brands):
    low = lib.norm(name)
    for b in brands:                       # longest first
        if low.startswith(b + ' ') or low == b:
            return b
    q = lib.norm(query)
    if q and len(q.split()) <= 3 and low.startswith(q + ' '):
        return q
    w = low.split()
    if not w:
        return ''
    if w[0] in GENERIC_FIRST or len(w[0]) <= 2:
        return ' '.join(w[:2])
    return w[0]


PG = re.compile(r'(\d+)\s*g(?:m|ms|rams)?\s*(?:of\s*)?(?:high\s*)?protein', re.I)


def main(paths):
    cat = lib.load()
    brands = sorted({lib.norm(x['b']) for x in cat} | {lib.norm(x['b']).replace(' ', '') for x in cat}, key=len, reverse=True)
    by_brand = defaultdict(list)
    for x in cat:
        by_brand[lib.norm(x['b'])].append((x, set(toks(x['nm'] + ' ' + (x.get('v') or '')))))
    dropped, keep = [], []
    seen = set()
    for f in sorted(paths):
        for r in csv.DictReader(open(f)):
            site, raw = r['site'], r['name']
            n = clean_name(site, raw)
            key = (site, n.lower())
            if key in seen:
                continue
            seen.add(key)
            if len(n) < 6:
                dropped.append([site, r['query'], n, 'name too short']); continue
            c, tier, why = scope(n)
            if not c:
                dropped.append([site, r['query'], n, why]); continue
            pr, mrp = prices(site, r.get('raw_card_text'))
            keep.append({'site': site, 'query': r['query'], 'name': n, 'cat': c, 'tier': tier, 'size': size_of(n + ' ' + (r.get('raw_card_text') or '')),
                         'price': pr, 'mrp': mrp, 'img': r.get('img') or '', 'brand': brand_of(n, r['query'], brands)})
    # ---------- 4. merge the same product across sites (pack sizes merge too) ----------
    groups = []
    gidx = defaultdict(list)
    for k in keep:
        t = set(toks(k['name']))
        b = k['brand'].replace(' ', '')
        hit = None
        for g in gidx[b]:
            if fuzz.token_set_ratio(' '.join(sorted(t)), ' '.join(sorted(g['t']))) >= 90 and len(t ^ g['t']) <= 2:
                hit = g; break
        if hit:
            hit['rows'].append(k); hit['t'] |= t if len(hit['t']) < 4 else set()
        else:
            g = {'t': t, 'rows': [k], 'brand': k['brand']}
            groups.append(g); gidx[b].append(g)
    # ---------- 5. compare with the catalog ----------
    KNOWN = {lib.norm(x['b']) for x in cat} | {lib.norm(x['b']).split()[0] for x in cat}
    out = []
    for g in groups:
        rows = g['rows']
        best = max(rows, key=lambda k: (k['site'] in ('blinkit', 'zepto'), -len(k['name'])))   # quick-commerce names are cleanest
        cands = by_brand.get(lib.norm(best['brand']), []) or by_brand.get(lib.norm(best['brand']).replace(' ', ''), [])
        if not cands:
            for b, lst in by_brand.items():
                if b.replace(' ', '') == lib.norm(best['brand']).replace(' ', ''):
                    cands = lst; break
        t = set(toks(best['name']))
        match, score = None, 0
        for x, xt in cands:
            if not xt or not t:
                continue
            s = len(t & xt) / len(xt)          # share of the catalog product's words present in this name
            extra, missing = R.flavour_conflict(x['nm'] + ' ' + (x.get('v') or ''), best['name'])
            if extra:                          # this name has a flavour the catalog product doesn't: another variant
                s = min(s, 0.5)
            if x['c'] != best['cat']:          # oats vs bar of the same brand line
                s = min(s, 0.5)
            ga, gb = PG.findall(best['name']), PG.findall(x['nm'] + ' ' + (x.get('v') or ''))
            if ga and gb and not set(ga) & set(gb):   # '21g protein' vs '11g protein'
                s = min(s, 0.5)
            if s > score:
                match, score = x, s
        in_cat = match is not None and score >= 0.75
        out.append({
            'status': 'in_catalog' if in_cat else 'candidate',
            'tier': min(k['tier'] for k in rows),
            'category': best['cat'],
            'brand': best['brand'].title(),
            'name': best['name'],
            'sizes': ' / '.join(sorted({k['size'] for k in rows if k['size']}))[:80],
            'sites': ','.join(sorted({k['site'] for k in rows})),
            'n_listings': len(rows),
            'price_seen': min([k['price'] for k in rows if k['price']], default=''),
            'mrp_seen': max([k['mrp'] for k in rows if k['mrp']], default=''),
            'priority': ('A' if any(k['site'] in ('blinkit', 'zepto') for k in rows) and min(k['tier'] for k in rows) == 1 else
                         'B' if any(k['site'] in ('blinkit', 'zepto') for k in rows) or (min(k['tier'] for k in rows) == 1 and lib.norm(best['brand']) in KNOWN) else 'C'),
            'closest_catalog': f"{match['id']} {match['b']} | {match['nm']}" if match else '',
            'match_score': round(score, 2),
            'img': best['img'],
            'other_names': ' || '.join(sorted({k['name'] for k in rows if k['name'] != best['name']}))[:400],
        })
    out.sort(key=lambda o: (o['status'] != 'candidate', o['priority'], o['tier'], o['category'], o['brand'], o['name']))
    cols = list(out[0].keys())
    with open(OUT, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(out)
    os.makedirs(os.path.dirname(DROP), exist_ok=True)
    with open(DROP, 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['site', 'query', 'name', 'why']); w.writerows(dropped)
    from collections import Counter
    print('unique cleaned names:', len(seen), '| dropped:', len(dropped), '| kept rows:', len(keep), '| products after merge:', len(out))
    print('drop reasons:', Counter(d[3] for d in dropped).most_common())
    print('status:', Counter(o['status'] for o in out))
    c = [o for o in out if o['status'] == 'candidate']
    print('candidates by tier:', Counter(o['tier'] for o in c))
    print('candidates by priority:', Counter(o['priority'] for o in c))
    print('priority A by category:', Counter(o['category'] for o in c if o['priority'] == 'A').most_common())


if __name__ == '__main__':
    main(sys.argv[1:] or glob.glob(SRC))
