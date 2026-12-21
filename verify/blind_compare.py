"""Compare Checker B (blind label reads, data/blind/resultNN.json) with products.json.

    python3 verify/blind_compare.py          -> verify/out/blind_compare.csv + summary

Checker B never saw our values. A field "agrees" when within 5 % (or 0.6 g; kcal 5 % or 8 kcal).
Per-serving-only reads are converted here with the serving size printed on the panel.
"""
import csv, glob, json, os, re, sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib

HERE = os.path.dirname(os.path.abspath(__file__))
F = ('pro', 'kcal', 'carb', 'sug', 'asug', 'fat', 'sfat', 'fib')


def close(f, a, b):
    if a is None or b is None:
        return None
    if f == 'kcal':
        return abs(a - b) <= max(8, 0.05 * max(a, b))
    return abs(a - b) <= max(0.6, 0.05 * max(a, b))


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r'-?\d+(?:\.\d+)?', str(v))
    return float(m.group(0)) if m else None


def blind_per100(r):
    p = r.get('per100') or {}
    vals = {f: num(p.get(f)) for f in F}
    if any(v is not None for v in vals.values()):
        return vals, 'per100'
    s = r.get('per_serving') or {}
    size = num(s.get('size_g'))
    if size:
        return {f: (None if num(s.get(f)) is None else round(num(s.get(f)) * 100 / size, 2)) for f in F}, f'per serving of {size:g}'
    return {}, None


def main():
    d = {x['id']: x for x in lib.load()}
    items = {i['id']: i for i in json.load(open(os.path.join(HERE, 'data', 'blind', 'items.json')))}
    rows, verdicts = [], Counter()
    for path in sorted(glob.glob(os.path.join(HERE, 'data', 'blind', 'result*.json'))):
        for r in json.load(open(path)):
            x = d.get(r['id'])
            if not x:
                continue
            why = items.get(r['id'], {}).get('why', '')
            found = r.get('panel_found')
            b, basis = blind_per100(r) if found == 'yes' else ({}, None)
            ours = x.get('n') or {}
            diffs, agree = [], []
            for f in F:
                c = close(f, ours.get(f), b.get(f))
                if c is True:
                    agree.append(f)
                elif c is False:
                    diffs.append(f"{f} ours {ours.get(f)} vs label {b.get(f)}")
            if found != 'yes':
                v = 'no_panel' if found in ('no_panel', 'unreadable') else found
            elif not agree and not diffs:
                v = 'no_overlap'
            elif diffs:
                v = 'differs'
            else:
                v = 'agrees'
            animal = r.get('animal_ingredients')
            sugars = r.get('added_sugars')
            tags = set(x.get('tg') or [])
            tagnote = []
            if 'vegan' in tags and isinstance(animal, list) and animal:
                tagnote.append(f"vegan tag but label lists {animal}")
            if 'no added sugar' in tags and isinstance(sugars, list) and sugars:
                tagnote.append(f"no-added-sugar tag but label lists {sugars}")
            verdicts[(why == 'sample', v)] += 1
            rows.append(dict(id=r['id'], brand=x['b'], name=x['nm'], why=why, verdict=v, confidence=r.get('confidence'),
                             basis=basis or '', diffs='; '.join(diffs), agree=','.join(agree), tags='; '.join(tagnote),
                             serving_ours=x.get('sv'), serving_pack=r.get('serving_on_pack'), net_qty=r.get('net_qty'), mrp=r.get('mrp'),
                             source=r.get('panel_source'), notes=(r.get('notes') or '')[:300]))
    out = os.path.join(HERE, 'out', 'blind_compare.csv')
    with open(out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ['id'])
        w.writeheader(); w.writerows(rows)
    for (s, v), n in sorted(verdicts.items()):
        print(f"{'random sample' if s else 'suspects':14} {v:14} {n}")
    print('->', os.path.relpath(out, lib.ROOT))


if __name__ == '__main__':
    main()
