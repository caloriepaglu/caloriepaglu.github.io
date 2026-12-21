/* Calorie Paglu search engine, copied from the homepage (index.html) so the test designs search exactly like the live site. Keep in sync if the homepage search changes. */
const SYN = [
  {k:'bar', w:['bar','bars','protein bar','energy bar','granola bar'], rel:['wafer','cookie','bites','brownie','block','minis']},
  {k:'wafer', w:['wafer','wafers'], rel:['bar','cookie']},
  {k:'cookie', w:['cookie','cookies','biscuit','biscuits'], rel:['wafer','bar']},
  {k:'chocolate', w:['chocolate','choco','choc','cocoa','cacao','brownie','fudge','dark chocolate','nutella'], rel:['mocha']},
  {k:'coffee', w:['coffee','cold coffee','cold brew','mocha','latte','cappuccino','espresso','frappe'], rel:[]},
  {k:'shake', w:['shake','shakes','milkshake','smoothie','rtd','protein drink'], rel:['milk','coffee']},
  {k:'drink', w:['drink','drinks','beverage','beverages'], rel:['shake','milk','lassi','water','buttermilk']},
  {k:'water', w:['protein water','water'], rel:[]},
  {k:'milk', w:['milk','doodh'], rel:['shake','lassi']},
  {k:'curd', w:['curd','dahi','yogurt','yoghurt','skyr','greek','greek yogurt'], rel:['lassi']},
  {k:'lassi', w:['lassi','buttermilk','chaas','chhach'], rel:['curd','milk']},
  {k:'chips', w:['chips','chip','crisps','puffs','pops','nachos','namkeen','bhujia','munchies','sticks','crackers','popped'], rel:['makhana']},
  {k:'makhana', w:['makhana','makhane','fox nut','fox nuts','lotus seed','phool makhana'], rel:['chips','chana']},
  {k:'chana', w:['chana','chickpea','fried gram','roasted chana'], rel:['makhana']},
  {k:'peanut', w:['peanut','peanuts','groundnut','pb'], rel:[]},
  {k:'spread', w:['peanut butter','pb','spread','nut butter','almond butter'], rel:[]},
  {k:'icecream', w:['ice cream','icecream','frozen dessert','kulfi','gelato','dessert','desserts'], rel:['pudding','mousse']},
  {k:'cereal', w:['oats','muesli','granola','cereal','flakes','breakfast','overnight oats'], rel:[]},
  {k:'paneer', w:['paneer','cottage cheese','tofu'], rel:[]},
  {k:'atta', w:['atta','flour','roti','chapati','besan'], rel:['bread']},
  {k:'bread', w:['bread','pav','bun','loaf'], rel:['atta']},
  {k:'soya', w:['soya','soy','soyabean','chunks','nuggets','granules'], rel:[]},
  {k:'pasta', w:['pasta','noodles','ramen','maggi'], rel:[]},
  {k:'berry', w:['strawberry','blueberry','berry','berries','raspberry','cranberry'], rel:[]},
  {k:'mango', w:['mango','alphonso'], rel:[]},
  {k:'banana', w:['banana'], rel:[]},
  {k:'vanilla', w:['vanilla','cookies and cream','cookies & cream','kesar','badam','thandai','elaichi'], rel:[]},
  {k:'caramel', w:['caramel','toffee','butterscotch','biscoff'], rel:[]},
  {k:'savoury', w:['savoury','savory','salty','spicy','masala','peri peri','chilli','chili','tangy','cheese','tomato','pudina','mint'], rel:[]},
  {k:'sweet', w:['sweet','dessert','craving','treat'], rel:['chocolate','caramel','icecream','vanilla','berry']},
  {k:'snack', w:['snack','snacks','munch','evening snack'], rel:['chips','makhana','bar','wafer','cookie']},
];
const FL_WORDS = {chocolate:'chocolate cocoa choco', coffee:'coffee', peanut:'peanut', caramel:'caramel sweet', berry:'berry sweet', tropical:'fruit fruity', nut:'nut nuts almond', vanilla:'vanilla sweet cream', masala:'savoury masala spicy salty', date:'date dates sweet', plain:'plain'};
const CAT_WORDS = {'Meat snacks':'jerky chicken meat non veg snack','Bars':'bar bars','Wafers & cookies':'wafer cookie','Chips & puffs':'chips puffs crisps snack','Makhana & roasted':'makhana roasted chana snack','Shakes':'shake drink milkshake','Protein water':'water drink','Milk, lassi & curd':'milk lassi curd dahi buttermilk drink','Yogurt & skyr':'yogurt curd dahi skyr greek','Paneer & tofu':'paneer tofu','Ice cream & desserts':'icecream ice cream dessert','Peanut butter & spreads':'peanut butter spread pb','Oats, muesli & cereal':'oats muesli cereal breakfast granola','Bread, atta & staples':'bread atta flour','Soya & ready-to-cook':'soya chunks','Other':''};
const STOP = new Set(['protein','proteins','high','rich','with','and','the','for','of','a','an','in','to','best','good','healthy','food','foods','product','products','g','gm','grams','me','show','find','some','any','options','option','that','is','are','india','buy','online','packed','packaged']);
const norm = s => s.toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9₹. ]+/g, ' ').replace(/\s+/g, ' ').trim();
const stem = w => w.length > 4 && w.endsWith('ies') ? w.slice(0, -3) + 'y' : w.length > 3 && w.endsWith('s') && !w.endsWith('ss') ? w.slice(0, -1) : w;
const words = s => norm(s).split(' ').filter(Boolean).map(stem);
let VOCAB = new Set();
const WORDKEY = {};
SYN.forEach(g => g.w.forEach(w => { WORDKEY[norm(w)] = g.k; }));
function lev(a, b, max) {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let p = Array.from({length: b.length + 1}, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const c = [i]; let m = i;
    for (let j = 1; j <= b.length; j++) { c[j] = Math.min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); m = Math.min(m, c[j]); }
    if (m > max) return max + 1; p = c;
  }
  return p[b.length];
}
const FLAVK = new Set(['chocolate','coffee','berry','mango','banana','vanilla','caramel','savoury','peanut']);
const COOKK = new Set(['paneer','atta','bread','soya','pasta']);
const phr = w => ' ' + words(w).filter(t => !STOP.has(t)).join(' ') + ' ';
const GW = SYN.map(g => ({k: g.k, ph: g.w.map(phr).filter(p => p.trim())}));
function indexProduct(r) {
  const f = new Map();
  const add = (txt, w) => words(txt).forEach(t => { if (!STOP.has(t)) f.set(t, Math.max(f.get(t) || 0, w)); });
  add(r.b, 3); add(r.nm, 3); add(r.v || '', 2.5); add(CAT_WORDS[r.c] || '', 2); add(FL_WORDS[r.fl2] || '', 1.6);
  (r.tg || []).forEach(t => add(t, 1.6)); add(r.ps_src || '', 0.8); add(r.cl || '', 0.5);
  const nm = phr(r.nm), vr = phr(r.v || ''), ca = phr((CAT_WORDS[r.c] || '') + ' ' + r.fm), fl = phr(FL_WORDS[r.fl2] || '');
  for (const g of GW) {
    const isF = FLAVK.has(g.k); let w = 0;
    for (const p of g.ph) {
      if (nm.includes(p)) w = Math.max(w, 3);
      if (ca.includes(p)) w = Math.max(w, 3);
      if (vr.includes(p)) w = Math.max(w, isF ? 3 : 1.4);
      if (fl.includes(p)) w = Math.max(w, 1.6);
    }
    if (w) f.set('#' + g.k, w);
  }
  r.idx = f; f.forEach((_, t) => { if (t[0] !== '#') VOCAB.add(t); });
}
const SINGLE = Object.keys(WORDKEY).filter(w => !w.includes(' ') && w.length >= 4);
function parseQuery(q) {
  let s = ' ' + q.toLowerCase().replace(/,/g, ' ') + ' ';
  const C = {}; const und = [];
  const num = '(\\d+(?:\\.\\d+)?)';
  let m;
  if ((m = s.match(new RegExp('(?:under|below|less than|<|max|upto|up to|within)\\s*' + num + '\\s*(?:k?cals?|calories|kcal)')))) { C.kmax = +m[1]; s = s.replace(m[0], ' '); und.push(`≤ ${m[1]} kcal per serving`); }
  else if ((m = s.match(new RegExp(num + '\\s*(?:k?cals?|calories|kcal)\\s*(?:or less|max|and under)')))) { C.kmax = +m[1]; s = s.replace(m[0], ' '); und.push(`≤ ${m[1]} kcal per serving`); }
  if ((m = s.match(new RegExp('(?:under|below|less than|<|max|upto|up to|within)\\s*(?:₹|rs\\.?|inr)\\s*' + num)) || s.match(new RegExp('(?:under|below|less than|<|max|upto|up to|within)\\s*' + num + '\\s*(?:₹|rs|rupees|inr)')))) { C.pmax = +m[1]; s = s.replace(m[0], ' '); und.push(`pack under ₹${m[1]}`); }
  if ((m = s.match(new RegExp('(?:over|above|more than|at least|min|>)\\s*' + num + '\\s*g(?:m|rams?)?\\s*(?:of\\s*)?protein')) || s.match(new RegExp(num + '\\s*g(?:m|rams?)?\\+?\\s*(?:of\\s*)?protein')))) { C.pmin = +m[1]; s = s.replace(m[0], ' '); und.push(`${m[1]} g+ protein per serving`); }
  if (/\b(low[- ]?cal(orie)?s?|light|lite|diet)\b/.test(s) && C.kmax == null) { C.kmax = 150; s = s.replace(/\b(low[- ]?cal(orie)?s?|light|lite|diet)\b/, ' '); und.push('≤ 150 kcal per serving'); }
  if (/\b(cheap|cheapest|budget|affordable|value|sasta)\b/.test(s)) { C.sort = 'c10'; s = s.replace(/\b(cheap|cheapest|budget|affordable|value|sasta)\b/g, ' '); und.push('cheapest protein first'); }
  if (/\b(lean|leanest)\b/.test(s)) { C.sort = 'dens'; s = s.replace(/\b(lean|leanest)\b/g, ' '); und.push('most protein per calorie'); }
  if (/\bnon[- ]?veg(etarian)?\b|\bnonveg\b/.test(s)) { C.diet = 'nv'; s = s.replace(/\bnon[- ]?veg(etarian)?\b|\bnonveg\b/g, ' '); und.push('non-veg'); }
  else if (/\b(veg|vegetarian|eggless|pure veg)\b/.test(s)) { C.diet = 'veg'; s = s.replace(/\b(pure veg|veg|vegetarian|eggless)\b/g, ' '); und.push('veg'); }
  if (/\b(vegan|plant[- ]?based|dairy[- ]?free)\b/.test(s)) { C.tag = 'vegan'; s = s.replace(/\b(vegan|plant[- ]?based|dairy[- ]?free)\b/g, ' '); und.push('vegan'); }
  if (/\b(no (added )?sugar|sugar[- ]?free|zero sugar|without sugar|diabetic)\b/.test(s)) { C.sugar = 1; s = s.replace(/\b(no (added )?sugar|sugar[- ]?free|zero sugar|without sugar|diabetic)\b/g, ' '); und.push('no added sugar'); }
  if (/\bketo\b/.test(s)) { C.tag = 'keto'; s = s.replace(/\bketo\b/g, ' '); und.push('keto'); }
  if (/\bgluten[- ]?free\b/.test(s)) { C.tag = 'gluten-free'; s = s.replace(/\bgluten[- ]?free\b/g, ' '); und.push('gluten-free'); }
  s = s.replace(/\b(low|zero|no) (cal|calorie)s?\b/g, ' ').replace(/\b(high|low)[- ]?(protein|calorie|cal|sugar|fat)\b/g, ' ');
  let n = ' ' + norm(s) + ' ';
  const concepts = [];
  const multi = Object.keys(WORDKEY).filter(w => w.includes(' ')).sort((a, b) => b.length - a.length);
  for (const w of multi) if (n.includes(' ' + w + ' ')) { concepts.push({label: w, key: WORDKEY[w], lit: words(w).filter(t => !STOP.has(t))}); n = n.replace(' ' + w + ' ', ' '); }
  for (const t of n.split(' ').filter(Boolean)) {
    if (STOP.has(t) || /^\d+$/.test(t)) continue;
    const st = stem(t);
    let key = WORDKEY[t] || WORDKEY[st] || null, label = t;
    if (!key && st.length >= 4 && !VOCAB.has(st)) { const mx = st.length >= 7 ? 2 : 1; const hitw = SINGLE.find(w => w[0] === st[0] && lev(st, w, mx) <= mx); if (hitw) { key = WORDKEY[hitw]; label = hitw; } }
    concepts.push({label, key, lit: [st], tok: st});
  }
  const seen = new Set(); const cs = concepts.filter(c => { const k = c.key || c.tok; if (seen.has(k)) return false; seen.add(k); return true; });
  cs.forEach(c => {
    const terms = new Map();
    if (c.key) {
      terms.set('#' + c.key, 1);
      const g = SYN.find(x => x.k === c.key); g.rel.forEach(rk => terms.set('#' + rk, .55));
      if (FLAVK.has(c.key)) c.lit.forEach(t => terms.set(t, 1.6));
      // products named with the exact words typed rank above synonyms ("skyr" before curd and lassi)
      else c.boost = c.lit;
    } else {
      terms.set(c.tok, 1);
      if (c.tok.length >= 4 && !VOCAB.has(c.tok)) { const mx = c.tok.length >= 7 ? 2 : 1; for (const v of VOCAB) if (v[0] === c.tok[0] && lev(c.tok, v, mx) <= mx) terms.set(v, .8); }
    }
    c.terms = terms;
  });
  return {C, concepts: cs, und: [...cs.map(c => c.key && (SYN.find(x => x.k === c.key).rel.length) ? `${c.label} + similar` : c.label), ...und], cook: cs.some(c => COOKK.has(c.key))};
}
function scoreProduct(r, Q) {
  if (!Q.concepts.length) return 1;
  let s = 0, hit = 0;
  for (const c of Q.concepts) {
    let best = 0;
    for (const [t, w] of c.terms) {
      const iw = r.idx.get(t);
      if (iw) best = Math.max(best, iw * w);
      else if (t[0] !== '#' && t.length >= 4) { for (const [it, iw2] of r.idx) if (it[0] !== '#' && it.length > t.length && it.startsWith(t)) { best = Math.max(best, iw2 * w * .7); break; } }
    }
    if (best > 0 && c.boost && c.boost.length && c.boost.every(t => (r.idx.get(t) || 0) >= 2.5)) best = Math.max(best, Math.min(...c.boost.map(t => r.idx.get(t))) * 1.3);
    if (best > 0) hit++; s += best;
  }
  if (!hit) return 0;
  return s * (hit === Q.concepts.length ? 2 : .6 * hit / Q.concepts.length);
}

const CAT_ORDER = ['Bars','Wafers & cookies','Chips & puffs','Makhana & roasted','Meat snacks','Shakes','Protein water','Milk, lassi & curd','Yogurt & skyr','Ice cream & desserts','Peanut butter & spreads','Oats, muesli & cereal','Paneer & tofu','Bread, atta & staples','Soya & ready-to-cook','Other'];
