"""BigBasket blocks page loads, but its URL slug is the product's own name
(https://www.bigbasket.com/pd/<pid>/<brand>-<product>-<flavour>-<size>/). Compare the slug with our product."""
import csv, json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import lib
from reconcile import flavour_conflict

GENERIC = {'foods', 'food', 'the', 'india', 'co', 'company', 'nutrition', 'naturals', 'organics', 'by', 'and'}
STOP = {'protein', 'high', 'with', 'and', 'the', 'of', 'g', 'gm', 'gms', 'grams', 'pack', 'bar', 'bars', 'no', 'added', 'sugar', 'free',
        'rich', 'in', 'for', 'x', 'plain', 'original', 'classic', 'regular', 'natural', 'premium', 'super', 'new'}


def slug_of(url):
    m = re.search(r'bigbasket\.com/pd/\d+/([^/?#]+)', url)
    return m.group(1).replace('-', ' ') if m else None


def check(x, url):
    s = slug_of(url)
    if not s:
        return None
    st = set(lib.norm(s).split())
    btoks = [w for w in lib.norm(x['b']).split() if w not in GENERIC] or lib.norm(x['b']).split()
    brand_ok = any(w in st for w in btoks) or lib.norm(x['b']).replace(' ', '') in lib.norm(s).replace(' ', '')
    words = [w for w in lib.norm(x['nm']).split() if w not in STOP | set(lib.norm(x['b']).split()) and not re.match(r'^\d', w) and len(w) > 2]
    cov = sum(w in st for w in words) / len(words) if words else 1
    extra, missing = flavour_conflict(x['nm'] + ' ' + (x.get('v') or ''), s)
    probs = []
    if not brand_ok:
        probs.append(f"brand '{x['b']}' not in BigBasket slug")
    if extra and missing:
        probs.append(f'slug flavour {extra}, ours {missing}')
    if cov < 0.5 and len(words) >= 2:
        probs.append(f'only {cov:.0%} of our name words in slug')
    return {'slug': s, 'cover': round(cov, 2), 'problems': probs}


if __name__ == '__main__':
    out = []
    for x in lib.load():
        for kind in ('offs', 'w'):
            for o in x.get(kind) or []:
                if 'bigbasket.com' in (o.get('url') or ''):
                    r = check(x, o['url'])
                    if r and r['problems']:
                        out.append({'id': x['id'], 'brand': x['b'], 'name': x['nm'], 'variant': x.get('v'), 'kind': kind,
                                    'url': o['url'], 'slug': r['slug'], 'problems': '; '.join(r['problems'])})
    os.makedirs(os.path.join(os.path.dirname(__file__), 'out'), exist_ok=True)
    with open(os.path.join(os.path.dirname(__file__), 'out', 'bb_slug_issues.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()) if out else ['id']); w.writeheader(); w.writerows(out)
    print('BigBasket links whose slug disagrees with the product:', len({(r['id'], r['url']) for r in out}))
    for r in out:
        print(r['id'], r['kind'], '|', r['brand'], '|', r['name'][:40], '|', r['variant'], '||', r['slug'][:80], '||', r['problems'])
