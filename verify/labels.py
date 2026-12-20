"""Find each product's nutrition-label image, read it with macOS Vision OCR, and compare to products.json.

    python3 verify/labels.py collect     # gather candidate image URLs per product
    python3 verify/labels.py ocr         # download + OCR every candidate (cached)
    python3 verify/labels.py match       # compare OCR'd label numbers with our per-100 / per-serving values

Candidate images come from:
  * BigBasket image CDN (works without opening bigbasket.com):
      https://www.bbassets.com/media/uploads/p/xxl/<pid>[-N]_<k>-<any-slug>.jpg
      pid = the number in the /pd/<pid>/ listing URL, N = 2..9 gallery position (none = main image),
      k = image version (usually 1; try 1..7). The slug is ignored by the CDN. Past the last gallery
      image the CDN returns a generic placeholder, so stop when the bytes repeat.
  * images recorded by fetch.py for every other listing (Shopify product images, Zepto/HealthKart/
    Flipkart/... gallery images).
Needs: pip install ocrmac requests pillow  (macOS only; Vision framework)
Outputs (local cache, not committed): verify/data/img/, verify/data/ocr/
Committed result: verify/data/label_match.json
"""
import hashlib, io, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib

DATA = os.path.join(lib.ROOT, 'verify', 'data')
IMG = os.path.join(DATA, 'img')
OCR = os.path.join(DATA, 'ocr')
CANDS = os.path.join(DATA, 'label_candidates.json')
MATCH = os.path.join(DATA, 'label_match.json')
UA = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36'}
BB = 'https://www.bbassets.com/media/uploads/p/s/'   # tiny thumbnails to enumerate the gallery
BBX = 'https://www.bbassets.com/media/uploads/p/xl/'  # 600 px copy used for OCR (xxl ~1000 px for hard labels)


def h(u):
    return hashlib.md5(u.encode()).hexdigest()[:20]


def latest_listings():
    p = os.path.join(DATA, 'listings.jsonl')
    out = {}
    if os.path.exists(p):
        for line in open(p):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get('status') == 'ok' or r['url'] not in out:
                out[r['url']] = r
    return out


def bb_gallery(pid, S):
    """Gallery image URLs for a BigBasket product id. Each gallery position has its own image version k
    (e.g. 40183664_7, 40183664-3_5), so probe k from high to low per position and keep the newest."""
    def probe(n):
        best, last = (None, None), None
        for k in range(1, 10):
            r = S.get(f'{BB}{pid}{n}_{k}-x.jpg', timeout=20)
            if r.status_code == 200 and r.headers.get('content-type', '').startswith('image'):
                best, last = (k, hashlib.md5(r.content).hexdigest()), k
            elif last is not None and k - last >= 2:
                break
        return best
    urls, hashes = [], set()
    for n in [''] + [f'-{i}' for i in range(2, 10)]:
        k, hh = probe(n)
        if k is None or hh in hashes:
            if n == '':
                continue  # main image missing but gallery may exist
            break
        hashes.add(hh)
        urls.append(f'{BBX}{pid}{n}_{k}-x.jpg')
    return urls


def collect():
    import requests
    d = lib.load()
    L = latest_listings()
    S = requests.Session(); S.headers.update(UA)
    old = json.load(open(CANDS)) if os.path.exists(CANDS) else {}
    pids = {}
    for x in d:
        for o in (x.get('offs') or []) + (x.get('w') or []):
            m = re.search(r'bigbasket\.com/pd/(\d+)', o.get('url') or '')
            if m:
                pids.setdefault(m.group(1), set()).add(x['id'])
    bbg = old.get('_bb', {})
    todo = [p for p in pids if p not in bbg]
    print('BigBasket pids to scan:', len(todo), flush=True)

    def one(p):
        try:
            return p, bb_gallery(p, S)
        except Exception as e:
            return p, []
    with ThreadPoolExecutor(12) as ex:
        for i, (p, urls) in enumerate(ex.map(one, todo)):
            bbg[p] = urls
            if i % 25 == 0:
                print(i, p, len(urls), flush=True)
                json.dump({**old, '_bb': bbg}, open(CANDS, 'w'))
    cands = {'_bb': bbg}
    for x in d:
        if not x.get('ok'):
            continue
        c = []
        for o in (x.get('offs') or []) + (x.get('w') or []):
            u = o.get('url') or ''
            m = re.search(r'bigbasket\.com/pd/(\d+)', u)
            if m:
                c += [dict(url=v, src='bigbasket-cdn', listing=u) for v in bbg.get(m.group(1), [])]
            r = L.get(u)
            if r and r.get('images'):
                c += [dict(url=v, src=r['platform'], listing=u) for v in r['images'] if v and v.startswith('http')]
        seen, cc = set(), []
        for e in c:
            if e['url'] not in seen:
                seen.add(e['url']); cc.append(e)
        cands[x['id']] = cc
    json.dump(cands, open(CANDS, 'w'), indent=0)
    print('products with candidates:', sum(1 for k, v in cands.items() if k != '_bb' and v), 'images:', sum(len(v) for k, v in cands.items() if k != '_bb'))


def _ocr_one(path):
    from ocrmac import ocrmac
    try:
        res = ocrmac.OCR(path, recognition_level='accurate').recognize()
        return [(t, round(c, 3), [round(b, 4) for b in box]) for t, c, box in res]
    except Exception as e:
        return {'error': str(e)[:200]}


def _download(u):
    import requests
    from PIL import Image
    p = os.path.join(IMG, h(u) + '.png')
    if os.path.exists(p):
        return u, p
    try:
        r = requests.get(u, headers=UA, timeout=30)
        if r.status_code != 200 or not r.headers.get('content-type', '').startswith('image'):
            return u, None
        im = Image.open(io.BytesIO(r.content))
        if im.mode in ('RGBA', 'LA', 'P'):
            im = im.convert('RGBA'); bg = Image.new('RGB', im.size, 'white'); bg.paste(im, mask=im.split()[3]); im = bg
        else:
            im = im.convert('RGB')
        if max(im.size) > 2200:
            im.thumbnail((2200, 2200))
        im.save(p)
        time.sleep(0.15)
        return u, p
    except Exception:
        return u, None


def ocr():
    os.makedirs(IMG, exist_ok=True); os.makedirs(OCR, exist_ok=True)
    cands = json.load(open(CANDS))
    urls = sorted({e['url'] for k, v in cands.items() if k != '_bb' for e in v})
    todo = [u for u in urls if not os.path.exists(os.path.join(OCR, h(u) + '.json'))]
    print('images to OCR:', len(todo), 'of', len(urls), flush=True)
    with ThreadPoolExecutor(8) as dl, ProcessPoolExecutor(5) as px:
        paths = list(dl.map(_download, todo))
        ok = [(u, p) for u, p in paths if p]
        print('downloaded', len(ok), flush=True)
        for i, ((u, p), res) in enumerate(zip(ok, px.map(_ocr_one, [p for _, p in ok], chunksize=4))):
            json.dump({'url': u, 'lines': res}, open(os.path.join(OCR, h(u) + '.json'), 'w'))
            if i % 200 == 0:
                print('ocr', i, flush=True)
        for u, p in paths:
            if not p:
                json.dump({'url': u, 'lines': [], 'error': 'download failed'}, open(os.path.join(OCR, h(u) + '.json'), 'w'))


# ------------------------------------------------------------------ matching
FIELDS = {
    'kcal': r'energy|calorie|kcal',
    'pro': r'protein',
    'carb': r'carbohydrate|carbs?\b|total carb',
    'sug': r'total sugars?|^sugars?\b|sugars?\s*\(|of which sugars|sugars',
    'asug': r'added sugars?',
    'fat': r'total fat|^fat\b|fats?\s*\(|fat\s*\d|^fat',
    'sfat': r'saturated|sat\.? fat',
    'fib': r'fib(re|er)',
}
NUM = re.compile(r'(?<![\d.])(\d{1,4}(?:[.,]\d{1,2})?)(?!\s*%)')


def rows_of(lines):
    """group OCR boxes into text rows by vertical position"""
    items = []
    for t, c, (x, y, w, hh) in lines:
        items.append((y + hh / 2, x, t, hh))
    items.sort()
    rows, cur = [], []
    for it in items:
        if cur and abs(it[0] - cur[-1][0]) > max(0.012, 0.6 * it[3]):
            rows.append(cur); cur = []
        cur.append(it)
    if cur:
        rows.append(cur)
    return [' '.join(t for _, _, t, _ in sorted(r, key=lambda z: z[1])) for r in rows]


def parse_label(lines):
    rows = rows_of(lines)
    text = '\n'.join(rows)
    found = {}
    for row in rows:
        low = row.lower()
        for f, pat in FIELDS.items():
            if f == 'sug' and 'added' in low:
                continue
            if f == 'fat' and ('saturated' in low or 'trans' in low or 'sat.' in low):
                continue
            if f == 'kcal' and 'from' in low and 'fat' in low:
                continue
            if f == 'pro' and re.search(r'protein\s*(bar|powder|blend|isolate|concentrate|crisp)', low):
                continue
            if re.search(pat, low):
                lab = re.split(r'\d', row, 1)[0]
                nums = [float(n.replace(',', '.')) for n in NUM.findall(row[len(lab):])]
                if nums:
                    found.setdefault(f, []).append(nums)
    is_label = len(found) >= 3 and ('pro' in found) and re.search(r'nutrition|nutritional|per\s*100|serving|energy|kcal', text, re.I)
    sv = re.findall(r'(?:serving size|per serve|per serving|serve size)[^\d]{0,20}(\d+(?:\.\d+)?)\s*(g|ml)', text, re.I)
    return {'is_label': bool(is_label), 'fields': found, 'serving_seen': [float(a) for a, _ in sv][:3], 'text': text[:3000]}


TEXT_PAIR = re.compile(r'([A-Za-z][A-Za-z .\-/]{1,40}?)\s*(?:\((?:g|kcal|mg|gm|kj|mcg)\))?\s*[:\-]?\s*(<?\s*\d+(?:\.\d+)?)\s*(?:g|kcal|gm)?\b', re.I)


def parse_text(text):
    """nutrition written as text on a listing page, e.g. Zepto 'Protein (g): 10.0, Total Fat (g): 4.7'"""
    found = {}
    for name, val in TEXT_PAIR.findall(text or ''):
        low = name.lower().strip()
        v = float(val.replace('<', '').strip())
        for f, pat in FIELDS.items():
            if f == 'sug' and 'added' in low:
                continue
            if f == 'fat' and ('saturated' in low or 'trans' in low or 'mufa' in low or 'pufa' in low):
                continue
            if re.search(pat, low):
                found.setdefault(f, []).append([v])
                break
    return {'is_label': len(found) >= 3 and 'pro' in found, 'fields': found, 'serving_seen': [], 'text': (text or '')[:1500]}


def tol(f, v):
    return {'kcal': max(6, 0.04 * v)}.get(f, max(0.6, 0.06 * v))


def compare(x, lab):
    n, sv = x.get('n') or {}, x.get('sv') or 0
    res = {}
    for f, rowsnums in lab['fields'].items():
        ours = n.get(f)
        if ours is None:
            continue
        nums = [v for r in rowsnums for v in r]
        targets = {'per100': ours}
        if sv:
            targets['perserving'] = ours * sv / 100
        hit = None
        for basis, t in targets.items():
            if any(abs(v - t) <= tol(f, t) for v in nums):
                hit = basis
                break
        res[f] = {'ours': ours, 'label_numbers': nums[:8], 'match': hit}
    return res


def scaled(x, lab):
    """If every label number is our per-100 value times one common factor r, the label is just a different
    serving basis (serving = r*100 g). Returns (r, fields_ok, fields_total) for the best r."""
    n = x.get('n') or {}
    best = (None, 0, 0)
    anchors = [v for f in ('pro', 'kcal') if f in lab['fields'] and n.get(f) for row in lab['fields'][f] for v in row]
    for f0 in ('pro', 'kcal'):
        if not n.get(f0) or f0 not in lab['fields']:
            continue
        for v0 in [v for row in lab['fields'][f0] for v in row]:
            r = v0 / n[f0]
            if not 0.05 <= r <= 12:
                continue
            ok = tot = 0
            for f, rows in lab['fields'].items():
                if n.get(f) is None:
                    continue
                tot += 1
                t = n[f] * r
                if any(abs(v - t) <= tol(f, t) for row in rows for v in row):
                    ok += 1
            if ok > best[1]:
                best = (round(r, 4), ok, tot)
    return best


def match():
    d = lib.load()
    cands = json.load(open(CANDS)) if os.path.exists(CANDS) else {}
    L = latest_listings()
    out = {}
    for x in d:
        if not x.get('ok'):
            continue
        best = None
        for e in cands.get(x['id'], []):
            p = os.path.join(OCR, h(e['url']) + '.json')
            if not os.path.exists(p):
                continue
            o = json.load(open(p))
            if not isinstance(o.get('lines'), list) or not o['lines']:
                continue
            lab = parse_label(o['lines'])
            if not lab['is_label']:
                continue
            cmp_ = compare(x, lab)
            core = [f for f in ('pro', 'kcal', 'carb', 'fat') if f in cmp_]
            score = sum(1 for f in cmp_ if cmp_[f]['match']) + 0.5 * sum(1 for f in core if cmp_[f]['match'])
            cand = {'image': e['url'], 'src': e['src'], 'listing': e['listing'], 'cmp': cmp_, 'score': score,
                    'serving_seen': lab['serving_seen'], '_lab': lab}
            if not best or score > best['score']:
                best = cand
        for o in (x.get('offs') or []) + (x.get('w') or []):
            r = L.get(o.get('url'))
            for key in ('nutrition_page_text', 'nutrition_text'):
                if r and r.get(key):
                    lab = parse_text(r[key])
                    if not lab['is_label']:
                        continue
                    cmp_ = compare(x, lab)
                    core = [f for f in ('pro', 'kcal', 'carb', 'fat') if f in cmp_]
                    score = sum(1 for f in cmp_ if cmp_[f]['match']) + 0.5 * sum(1 for f in core if cmp_[f]['match'])
                    cand = {'image': None, 'page_text': r[key][:600], 'src': r['platform'] + ' page text', 'listing': o['url'],
                            'cmp': cmp_, 'score': score, 'serving_seen': [], '_lab': lab}
                    if not best or score > best['score']:
                        best = cand
        if not best:
            out[x['id']] = {'verdict': 'no_label_image'}
            continue
        c = best['cmp']
        core = [f for f in ('pro', 'kcal', 'carb', 'fat') if f in c]
        okc = [f for f in core if c[f]['match']]
        bad = [f for f in c if not c[f]['match']]
        if 'pro' in okc and 'kcal' in okc and len(okc) == len(core) and not bad:
            v = 'match'
        elif 'pro' in okc and 'kcal' in okc and len(bad) <= 1:
            v = 'match_minor'
        else:
            v = 'mismatch'
        extra = {}
        if v == 'mismatch':
            lab = best.get('_lab')
            if lab:
                r, ok, tot = scaled(x, lab)
                if r and tot >= 3 and ok >= tot - 1 and ok >= 3:
                    v = 'match_scaled'
                    extra = {'implied_serving': round(r * 100, 1), 'scaled_ok': f'{ok}/{tot}'}
        best.pop('_lab', None)
        out[x['id']] = {'verdict': v, 'bad_fields': bad, **extra, **best}
    json.dump(out, open(MATCH, 'w'), indent=0)
    from collections import Counter
    print(Counter(v['verdict'] for v in out.values()))




def batches(n_per=15):
    """write review batches for agents: products whose label OCR disagrees with our values"""
    d = {x['id']: x for x in lib.load()}
    M = json.load(open(MATCH))
    cands = json.load(open(CANDS))
    os.makedirs(os.path.join(DATA, 'review'), exist_ok=True)
    items = []
    for pid, m in M.items():
        if m.get('verdict') not in ('mismatch', 'match_minor'):
            continue
        x = d[pid]
        imgs = []
        if m.get('image'):
            imgs.append(os.path.join(IMG, h(m['image']) + '.png'))
        # other label-looking images of the same product, as backup
        for e in cands.get(pid, []):
            p = os.path.join(OCR, h(e['url']) + '.json')
            if e['url'] != m.get('image') and os.path.exists(p):
                o = json.load(open(p))
                if isinstance(o.get('lines'), list) and parse_label(o['lines'])['is_label']:
                    imgs.append(os.path.join(IMG, h(e['url']) + '.png'))
        items.append({'id': pid, 'brand': x['b'], 'name': x['nm'], 'variant': x.get('v'), 'unit': x['u'], 'serving': x.get('sv'),
                      'ours_per100': x['n'], 'label_image_files': imgs[:4],
                      'label_image_urls': [m.get('image')] if m.get('image') else [],
                      'page_text': m.get('page_text'), 'listing': m.get('listing'),
                      'ocr_disagrees_on': m.get('bad_fields')})
    for i in range(0, len(items), n_per):
        json.dump(items[i:i + n_per], open(os.path.join(DATA, 'review', f'batch{i // n_per:02d}.json'), 'w'), indent=1)
    print('review items:', len(items), 'batches:', (len(items) + n_per - 1) // n_per)


if __name__ == '__main__':
    {'collect': collect, 'ocr': ocr, 'match': match, 'batches': batches}[sys.argv[1]]()
