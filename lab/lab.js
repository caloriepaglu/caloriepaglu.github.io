/* Calorie Paglu design lab: data, search, product sheet and product list shared by the test homepages /v3 to /v6.
   Load lab/engine.js (the homepage's search engine) before this file. */
const CP = (() => {
'use strict';
const ROOT = document.documentElement.dataset.root || '../';
const VER = document.documentElement.dataset.v || '';
const $ = (s, el = document) => el.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const inr0 = v => '₹' + Math.round(v).toLocaleString('en-IN');
const inr = v => '₹' + (v >= 100 ? Math.round(v).toLocaleString('en-IN') : (Math.round(v * 10) / 10).toLocaleString('en-IN'));
const f1 = v => (Math.round(v * 10) / 10).toLocaleString('en-IN');
const nf = v => v.toLocaleString('en-IN');

/* verdicts: same cut-offs as the live site */
const grade = p => p >= 35 ? 'High protein' : p >= 20 ? 'Mid protein' : 'Low protein';
const tone = p => p >= 35 ? 'g' : p >= 20 ? 'a' : 'r';
const cword = r => !r.c10 || !r.pv ? null : r.c10 <= 30 ? 'Cheap' : r.c10 <= 60 ? 'Mid-price' : 'Costly';  // no price verdict on an unconfirmed price
const CT = {Cheap: 'g', 'Mid-price': 'a', Costly: 'r'};
const CAT_LABEL = {'Milk, lassi & curd': 'Milk & lassi', 'Peanut butter & spreads': 'Peanut butter', 'Oats, muesli & cereal': 'Oats & muesli', 'Bread, atta & staples': 'Bread & atta', 'Soya & ready-to-cook': 'Soya', 'Ice cream & desserts': 'Ice cream', 'Makhana & roasted': 'Makhana'};
const catLabel = c => CAT_LABEL[c] || c;
const NOUN = {'Bars': 'bar', 'Shakes': 'shake', 'Milk, lassi & curd': 'drink', 'Yogurt & skyr': 'cup', 'Protein water': 'bottle', 'Ice cream & desserts': 'tub', 'Peanut butter & spreads': 'jar'};
const noun = r => NOUN[r.c] || 'pack';
const claim = r => { const m = r.nm.match(/(\d+(?:\.\d+)?)\s*g(?:m|rams?)?\s*(?:of\s*)?protein/i); return m ? `${m[1]}g protein` : /rich in protein/i.test(r.nm) ? 'rich in protein' : /high protein/i.test(r.nm) && r.ps < 8 ? 'high protein' : `${Math.round(r.ps)}g protein`; };
const SHORT = {a400: 'The Whole Truth bar', a42: 'Chase bar', a279: 'RiteBite Max', a126: 'Happilo bar', a330: 'The Drill bar', a967: 'Amul protein lassi', a618: 'Fabbox chips', a1034: 'Milky Mist Skyr', c1: 'Miracle Pops', a807: 'Epigamia Turbo shake'};
const short = r => SHORT[r.id] || r.b;
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
/* count a number up from 0 (skipped for people who turn motion off) */
function count(el, to, suffix = '%', ms = 650) {
  cancelAnimationFrame(el._raf);
  if (reduce || !ms) { el.textContent = Math.round(to) + suffix; return; }
  const t0 = performance.now();
  const step = t => { const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3); el.textContent = Math.round(to * e) + suffix; if (k < 1) el._raf = requestAnimationFrame(step); };
  el._raf = requestAnimationFrame(step);
}
const per10 = r => r.c10 ? `${inr0(r.c10)} per 10 g protein` : 'Price not found';

const track = (ev, props) => { try { if (window.posthog && posthog.capture) posthog.capture(ev, {site_version: VER, ...(props || {})}); } catch (e) {} };

const I = {
  x: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  back: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 5-7 7 7 7"/></svg>',
  chev: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>',
};

let P = [], byId = {}, okN = 0, cats = [];
const TOTAL = '1,000+';   // never show the exact product count

/* ---------- small renderers ---------- */
const img = (r, cls = '', extra = '', eager = false) => `<span class="ph ${cls}${r.im ? '' : ' noimg'}" data-b="${esc(r.b)}">${r.im ? `<img src="${ROOT}${esc(r.im)}" alt="" ${eager ? '' : 'loading="lazy" '}decoding="async">` : ''}${extra}</span>`;
const badge = (r, word = ' protein') => r.ok ? `<span class="bd b-${tone(r.pct)}">${Math.round(r.pct)}%${word}</span>` : '<span class="bd" style="background:#fff;color:var(--mute)">No label yet</span>';
const vd = r => { if (!r.ok) return ''; const g = grade(r.pct), c = cword(r); return `<span class="vd"><i class="b-${tone(r.pct)}">${g}</i>${c ? `<i class="b-${CT[c]}">${c}</i>` : ''}</span>`; };
/* product card ("Card B, text, numbers bold"): price bold; name regular; kcal and protein as one line with bold numbers; verdict as soft pills */
const INFO = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><path d="M12 10.8v6"/><circle cx="12" cy="7.4" r=".6"/></svg>';
const perUnit = r => r.c === 'Bars' ? 'bar' : `${f1(r.sv)} ${r.u}`;
const pserv = r => r.c10 && r.ps ? r.c10 * r.ps / 10 : null;
const cap = t => t ? t[0].toUpperCase() + t.slice(1) : t;
const fact = t => `<i class="pf">${esc(t)}</i>`;
const vpill = (t, txt) => `<i class="pv-${t}">${esc(txt)}</i>`;
const verdictPills = r => r.ok ? vpill(tone(r.pct), grade(r.pct)) + (cword(r) ? vpill(CT[cword(r)], cword(r)) : '') : '';
const card = r => `<button class="pc" type="button" data-pid="${esc(r.id)}" aria-label="${esc(r.b + ' ' + r.nm)}${r.ok ? `: ${Math.round(r.pct)}% protein` : ''}">${img(r, 'pci', `<span class="pci-i">${INFO}</span>${r.ok ? `<span class="pci-p t-${tone(r.pct)}">${Math.round(r.pct)}% protein</span>` : ''}`)}
  ${pserv(r) ? `<span class="pcp"><b>${inr0(pserv(r))}</b> per ${esc(perUnit(r))}</span><span class="pc10">${inr0(r.c10)} per 10 g protein</span>` : '<span class="pcp"><b class="np">No price yet</b></span>'}
  <span class="pcn">${esc(r.b + ' ' + r.nm)}</span>
  ${r.ok ? `<span class="pcf"><b>${Math.round(r.ks)} kcal</b> · <b>${f1(r.ps)} g</b> protein</span><span class="pct">${verdictPills(r)}</span>` : '<span class="pcf">No readable label yet</span>'}</button>`;
document.addEventListener('error', e => { const t = e.target; if (t.tagName === 'IMG' && t.parentNode && t.parentNode.classList.contains('ph')) { t.parentNode.classList.add('noimg'); t.remove(); } }, true);

/* ---------- search (same engine and filters as the live site) ---------- */
const REL = (a, b) => ((b._rel || 0) + (b.ok ? 0 : -50) + (b.sc || 0) / 60) - ((a._rel || 0) + (a.ok ? 0 : -50) + (a.sc || 0) / 60);
const SORTS = {
  dens: (a, b) => (b.dens ?? -1) - (a.dens ?? -1),
  // only confirmed prices (pv) can rank: unconfirmed ones come after all confirmed ones
  c10: (a, b) => ((a.pv ? 0 : 1) - (b.pv ? 0 : 1)) || (a.c10 ?? 1e9) - (b.c10 ?? 1e9),
  ks: (a, b) => (a.ks ?? 1e9) - (b.ks ?? 1e9),
  rel: REL,
};
function search(q) {
  const Q = parseQuery(q || ''), C = Q.C;
  if (!Q.concepts.length && !Object.keys(C).length) return [];
  const out = P.filter(r => {
    if (C.diet === 'veg' && r.nv) return false;
    if (C.diet === 'nv' && !r.nv) return false;
    if (C.kmax != null && !(r.ks <= C.kmax)) return false;
    if (C.pmax != null && !(r.offs && r.offs[0] && r.offs[0].pr <= C.pmax)) return false;
    if (C.pmin != null && !(r.ps >= C.pmin)) return false;
    if (C.tag && !(r.tg || []).includes(C.tag)) return false;
    if (C.sugar && !(r.tg || []).some(t => t === 'no added sugar' || t === 'sugar-free')) return false;
    if (Q.concepts.length) { r._rel = scoreProduct(r, Q); if (!r._rel) return false; }
    else { r._rel = 1; if (!r.ok) return false; }
    return true;
  });
  /* keep only solid matches, so "lean bar under ₹100" sorted leanest-first doesn't lead with a milkshake */
  let res = out;
  if (Q.concepts.length) { const top = Math.max(0, ...out.map(r => r._rel)); res = out.filter(r => r._rel >= top * .5); }
  res.sort(C.sort ? SORTS[C.sort] : REL);
  return fullFirst(wantsNV(q, C) ? res : vegFirst(res));
}
/* only a few non-veg products: keep them below veg ones unless someone asks for them */
const NVQ = /\b(chicken|eggs?|fish|tuna|prawns?|meat|mutton|jerky|non[- ]?veg|nonveg)\b/i;
const wantsNV = (q, C) => (C && C.diet === 'nv') || NVQ.test(q || '');
const vegFirst = a => a.filter(r => !r.nv).concat(a.filter(r => r.nv));
/* complete = a readable label and a price. Incomplete products only appear in search results, after the complete ones */
const full = r => !!(r.ok && r.c10);
const fullFirst = a => a.filter(full).concat(a.filter(r => !full(r)));

/* a leaner product from the same shelf: clearly more protein per calorie, similar protein, not much pricier */
function swapFor(r) {
  if (!r || !r.ok) return null;
  const c = P.filter(x => full(x) && x.im && x.c === r.c && x.id !== r.id && x.b !== r.b && (r.nv || !x.nv)
    && x.pct >= r.pct + 8 && x.ps >= r.ps * .75 && x.ks <= r.ks * 1.05 && (!r.c10 || !x.c10 || x.c10 <= r.c10 * 1.25));
  c.sort((a, b) => (b.sc ?? 0) - (a.sc ?? 0) || b.pct - a.pct);
  return c[0] || null;
}

/* ---------- layers (product sheet, product list) with real back-button support ---------- */
const stack = [];
let focusBack = {};
function pushLayer(name, hash) {
  focusBack[name] = document.activeElement;
  stack.push(name);
  document.body.classList.add('cp-' + name, 'cp-lock');
  history.pushState({cp: stack.length}, '', hash);
}
function hideLayer(name) {
  document.body.classList.remove('cp-' + name);
  if (name === 'search') { const i = document.getElementById('cp-ssq'); if (i) i.blur(); }
  if (name === 'sheet') endView();
  if (!stack.length) document.body.classList.remove('cp-lock');
  const f = focusBack[name]; if (f && f.focus && document.contains(f)) f.focus({preventScroll: true});
}
addEventListener('popstate', () => {
  const d = (history.state && history.state.cp) || 0;
  while (stack.length > d) hideLayer(stack.pop());
});
const closeTop = () => { if (stack.length) history.back(); };
addEventListener('keydown', e => { if (e.key === 'Escape' && stack.length && !e.defaultPrevented) closeTop(); });

/* ---------- product sheet ---------- */
const ISS_TXT = {"Printed calories don't match protein, carbs and fat": 'The calories printed on the pack don’t add up from its protein, carbs and fat. We show the label as printed.'};
/* price against the category median, in plain words */
const premTxt = p => p >= 0.9 && p <= 1.1 ? 'Its protein costs about the typical price in its category.' : `Its protein costs ${Math.round(Math.abs(1 - p) * 100)}% ${p < 1 ? 'less' : 'more'} than the typical price in its category.`;
const fmtDate = d => { const t = new Date(d + 'T00:00:00'); return isNaN(t) ? d : t.toLocaleDateString('en-IN', {day: 'numeric', month: 'short', year: 'numeric'}); };
const ckDate = d => new Date(d + 'T00:00:00').toLocaleDateString('en-IN', {day: 'numeric', month: 'short'});
function srcTxt(ns) {
  const t = (ns || '').toLowerCase();
  if (!t || t.startsWith('none')) return '';
  if (/pack image|label|ocr/.test(t)) return 'the pack label';
  if (/open food facts/.test(t)) return 'Open Food Facts (a community food database)';
  if (/press|article|launch|funding|business today/.test(t)) return 'the brand’s launch announcement';
  if (/bigbasket/.test(t)) return 'the BigBasket listing';
  if (/brand|products\.json|amul\.com|myprotein|lofoods/.test(t)) return 'the brand’s website';
  return 'the shop listing';
}
function labelRows(r) {
  const n = r.n, k = r.sv / 100;
  const L = [['Energy', 'kcal', n.kcal, 0], ['Protein', 'g', n.pro, 0], ['Carbohydrate', 'g', n.carb, 0], ['of which sugars', 'g', n.sug, 1], ['added sugars', 'g', n.asug, 1], ['Fat', 'g', n.fat, 0], ['saturated', 'g', n.sfat, 1], ['Fibre', 'g', n.fib, 0]];
  return L.filter(x => x[2] != null).map(([l, u, v, ind]) => `<tr class="${ind ? 'ind' : ''}"><td>${l}</td><td>${f1(v)} ${u}</td><td>${f1(v * k)} ${u}</td></tr>`).join('');
}
const ISSUE = [['price', 'Price'], ['nutrition', 'Nutrition'], ['photo', 'Photo'], ['link', 'Shop link'], ['other', 'Other']];
function sheetHTML(r) {
  const sw = swapFor(r), offs = r.offs || [], seen = new Set(offs.map(o => o.p));
  const per = `${r.c === 'Bars' ? 'per bar' : 'per serving'} (${f1(r.sv)} ${esc(r.u)}${r.svt ? ', typical serving' : ''})`;
  const tags = [r.nv ? 'Non-veg' : 'Veg', r.pr === 'cook' ? 'Kitchen staple' : 'Ready to eat', ...(r.tg || [])].map(cap);
  const buy = offs.map((o, i) => `<div class="sbuy"><div><b>${esc(o.p)}${i === 0 && offs.length > 1 && r.pv ? '<span class="sbest">Best price</span>' : ''}</b><small>${inr(o.pr)} for ${f1(o.sz)} ${esc(r.u)}${o.mrp && o.mrp > o.pr ? ` · MRP ${inr(o.mrp)}` : ''}${o.per ? ` · ${inr(o.per)} per 100 ${esc(r.u)}` : ''}${o.dl ? ' · one-off deal' : ''}${o.t ? ` · confirmed ${ckDate(o.ck)}` : o.ck ? ` · seen ${ckDate(o.ck)}, not yet confirmed` : ' · not yet confirmed'}</small></div>${o.url ? `<a href="${esc(o.url)}" target="_blank" rel="noopener" data-shop="${esc(o.p)}">Open</a>` : ''}</div>`).join('')
    + (r.w || []).filter(w => !seen.has(w.p) && w.url).map(w => `<div class="sbuy"><div><b>${esc(w.p)}</b><small>${w.k === 'search' ? 'Listed here; price not captured' : 'Price not captured'}</small></div><a href="${esc(w.url)}" target="_blank" rel="noopener" data-shop="${esc(w.p)}">${w.k === 'search' ? 'Search' : 'Open'}</a></div>`).join('');
  const alts = r.ok && r.c10 ? P.filter(x => full(x) && x.pv && x.im && x.c === r.c && x.id !== r.id && x.pct >= r.pct && x.c10 < r.c10 * .85 && (r.nv || !x.nv)).sort((a, b) => (b.sc ?? 0) - (a.sc ?? 0)).slice(0, 3) : [];
  const facts = [['Protein source', r.ps_src], ['Sweetener', r.sw], ['Ingredients and claims', r.cl]].filter(x => x[1] && !/^none listed$/i.test(x[1]));
  const issues = r.ok ? (r.iss || []).filter(i => ISS_TXT[i]).map(i => `<div class="snote">${esc(ISS_TXT[i])}</div>`).join('') : '';
  const src = srcTxt(r.ns);
  return `${img(r, 'sp', '', true)}
    <p class="sbr">${esc(r.b)}</p><h2 class="sh2" id="cp-st">${esc(r.nm)}</h2>${r.v ? `<p class="svar">${esc(r.v)}</p>` : ''}
    <div class="stags">${tags.map(fact).join('')}</div>
    ${r.ok ? `<div class="sbig"><b class="t-${tone(r.pct)}">${Math.round(r.pct)}%</b><span>of its calories<br>come from protein</span></div>
    <div class="bar sbar"><i style="width:${Math.min(100, r.pct).toFixed(0)}%"></i></div>
    <div class="stags">${verdictPills(r)}</div>
    <div class="sst">
      <div><b>${f1(r.ps)} g</b><span>protein</span></div>
      <div><b>${Math.round(r.ks)}</b><span>kcal</span></div>
      ${r.c10 ? `<div><b>${inr0(r.c10)}</b><span>per 10 g protein${r.pv ? '' : ', unconfirmed'}</span></div>` : '<div><b class="np">No price yet</b><span>we couldn’t find one</span></div>'}
      <div><b>${r.sc ?? '–'}<small>/100</small></b><span>lean score${r.est ? ' (estimated)' : ''}</span></div>
    </div>
    <p class="sper">Protein and calories ${per}.${r.c10 && r.prem != null ? ' ' + premTxt(r.prem) : ''}</p>`
    : (r.part ? `<div class="snote">Only the protein figure (${f1(r.n.pro)} g per 100 ${esc(r.u)}) is published for this product. Without calories we can’t score it yet.</div>` : '<div class="snote">We haven’t found a readable nutrition label for this product yet, so it isn’t scored. Price and links are below.</div>')}
    ${issues}
    ${sw ? `<button class="sswap" type="button" data-swap="${esc(sw.id)}">${img(sw)}<span><small>Leaner swap</small><strong>${esc(sw.b)} · ${Math.round(sw.pct)}% protein</strong></span>${I.chev}</button>` : ''}
    <h3 class="sh3">Where to buy</h3>${buy || '<p class="sfoot">No listing captured yet.</p>'}
    ${alts.length ? `<h3 class="sh3">Same category, more protein per rupee</h3><div class="salts">${alts.map(card).join('')}</div>` : ''}
    ${r.ok ? `<details class="slab" open><summary>Nutrition label</summary><table><thead><tr><th></th><th>per 100 ${esc(r.u)}</th><th>${per}</th></tr></thead><tbody>${labelRows(r)}</tbody></table>${src ? `<p class="sfoot">Source: ${esc(src)}.</p>` : ''}</details>` : ''}
    ${facts.length ? `<details class="slab" open><summary>Details</summary><dl class="sfacts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl></details>` : ''}
    <p class="sfoot">Checked ${esc(fmtDate(r.dt))}. ${r.im ? 'Photo from the retailer or brand listing.' : 'Photo not found yet.'} Prices change often; confirm on the shop before buying.</p>
    <div class="sfb" data-fbp="${esc(r.id)}"><button class="linkb" type="button" data-fbwrong>Spot a wrong number? Tell us</button></div>`;
}
let viewing = null;
const endView = () => { if (viewing) { track('product_view_ended', {product_id: viewing.id, seconds: Math.round((Date.now() - viewing.t) / 1000)}); viewing = null; } };
function openSheet(id, opt = {}) {
  const r = byId[id]; if (!r) return;
  endView();
  const sb = $('#cp-sb'), inPlace = stack[stack.length - 1] === 'sheet';
  if (inPlace && !reduce) {
    sb.classList.add('swapping');
    setTimeout(() => { sb.innerHTML = sheetHTML(r); $('#cp-sheet').scrollTo({top: 0}); sb.classList.remove('swapping'); }, 120);
  } else { sb.innerHTML = sheetHTML(r); $('#cp-sheet').scrollTop = 0; }
  if (inPlace) history.replaceState(history.state, '', '#p-' + id);
  else pushLayer('sheet', '#p-' + id);
  setTimeout(() => $('#cp-sheet .cp-x').focus({preventScroll: true}), 40);
  track('product_viewed', {product_id: id, brand: r.b, product_name: r.nm, category: r.c, food_type: r.pr, scored: !!r.ok, source: opt.from || 'tile', position: opt.pos || null, nested: inPlace});
  viewing = {id, t: Date.now()};
}

/* ---------- product list ---------- */
const L = {cat: 'All', q: '', sort: 'dens', shown: 24};
const SORT_LBL = [['rel', 'Best match'], ['dens', 'Leanest'], ['c10', 'Cheapest protein'], ['ks', 'Fewest kcal']];
function listRows() {
  let a = L.q ? search(L.q) : P.filter(full);
  if (L.q && !a.length) a = liveSearch(L.q).rows;
  L.none = !!L.q && !a.length;   // the search itself found nothing (not just this shelf)
  if (L.cat !== 'All') a = a.filter(r => r.c === L.cat);
  if (L.sort !== 'rel') a = a.slice().sort(SORTS[L.sort]);
  const b = L.q && wantsNV(L.q, parseQuery(L.q).C) || L.cat === 'Meat snacks' ? a : vegFirst(a);
  return L.q ? fullFirst(b) : b;
}
function renderList(glide) {
  const a = listRows();
  $('#cp-lh').textContent = L.q ? `“${L.q}”` : L.cat === 'All' ? 'All products' : catLabel(L.cat);
  $('#cp-ln').textContent = `${nf(a.length)} product${a.length === 1 ? '' : 's'}`;
  $('#cp-lc').innerHTML = [{c: 'All'}, ...cats].map(x => `<button type="button" data-lcat="${esc(x.c)}" aria-pressed="${L.cat === x.c}">${esc(catLabel(x.c))}</button>`).join('');
  centerChip(!!glide);
  $('#cp-ls').innerHTML = SORT_LBL.filter(([k]) => k !== 'rel' || L.q).map(([k, l]) => `<button type="button" data-lsort="${k}" aria-pressed="${L.sort === k}">${l}</button>`).join('');
  $('#cp-list').classList.toggle('noresults', L.none);
  if (L.none) $('#cp-ln').textContent = '';
  $('#cp-lg').innerHTML = a.length ? a.slice(0, L.shown).map(card).join('')
    : L.none ? `<div style="grid-column:1/-1">${emptyHTML(L.q)}</div>`
    : `<p class="lnone" style="grid-column:1/-1">No “${esc(L.q)}” in ${esc(catLabel(L.cat))}. <button class="linkb" type="button" data-lcat="All">Show all shelves</button></p>`;
  $('#cp-lm').hidden = a.length <= L.shown;
  if (glide) { const g = $('#cp-lg'); g.classList.remove('gin'); void g.offsetWidth; g.classList.add('gin'); }
}
/* keep the selected shelf in the middle of the filter row */
function centerChip(smooth) {
  const row = $('#cp-lc'), b = row && row.querySelector('[aria-pressed=true]'); if (!b) return;
  const go = () => row.scrollTo({left: Math.max(0, b.offsetLeft - (row.clientWidth - b.offsetWidth) / 2), behavior: smooth && !reduce ? 'smooth' : 'auto'});
  requestAnimationFrame(go);
}
function openList(opt = {}) {
  const from = opt.from || ''; opt = {...opt}; delete opt.from;
  Object.assign(L, {cat: 'All', q: '', sort: 'dens'}, opt, {shown: 24});
  if (L.q && !opt.sort) L.sort = 'rel';
  $('#cp-lq').value = L.q; $('#cp-lq').dispatchEvent(new Event('change'));
  renderList();
  $('#cp-list').scrollTop = 0;
  if (!stack.includes('list')) pushLayer('list', '#all');
  if (L.q) track('search_see_all', {query: L.q.slice(0, 80), sort: L.sort, from}); else track('category_tile_selected', {category: L.cat, from});
}

/* ---------- live search box with instant verdicts ---------- */
const TRY = ['Yoga Bar', 'Amul lassi', 'protein chips', 'skyr', 'peanut butter'];
const EXQ = ['chocolate bar under 200 kcal', 'lean bar under ₹100', '20 g protein drink', 'chips under ₹50', 'high protein curd'];
const HINT_CATS = ['Bars', 'Chips & puffs', 'Yogurt & skyr', 'Shakes', 'Milk, lassi & curd'];
const SI = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/></svg>';
/* limits the search read from a sentence (kcal, price, protein, veg), as one plain line */
const plainLimit = u => u === 'most protein per calorie' ? 'leanest first' : u.replace(/^≤ /, 'up to ').replace(/(\d+) g\+ /, '$1 g or more ');
const filtersLine = Q => { const l = Q.und.slice(Q.concepts.length).map(plainLimit); return l.length ? `<p class="dfil">Filters: ${esc(l.join(' · '))}</p>` : ''; };
/* recent searches live in this browser only */
const store = {get: k => { try { return JSON.parse(localStorage.getItem(k) || '[]'); } catch (e) { return []; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }};
const addRecent = q => { q = (q || '').trim(); if (q.length < 2) return; store.set('cp-recent', [q, ...store.get('cp-recent').filter(x => x.toLowerCase() !== q.toLowerCase())].slice(0, 8)); };
const isPhone = () => matchMedia('(max-width: 759px)').matches;
const recentChips = () => store.get('cp-recent').map(t => `<button type="button" data-try="${esc(t)}">${SI}${esc(t)}</button>`).join('');
const exampleRows = () => EXQ.map(x => `<button class="hx" type="button" data-try="${esc(x)}"><span class="si">${SI}</span><span><b>${esc(x)}</b></span></button>`).join('');
const resultRow = (r, i, uid) => `<button type="button" class="dr" role="option" ${uid ? `id="${uid}-${i}" data-i="${i}"` : `data-pid="${esc(r.id)}" data-from="search"`}>${img(r)}<span class="nm"><small>${esc(r.b)}</small><span class="nt">${esc(r.nm)}</span>${r.ok ? `<em>${f1(r.ps)} g protein · ${Math.round(r.ks)} kcal</em>` : ''}</span><span class="pv">${r.ok ? `<b class="t-${tone(r.pct)}">${Math.round(r.pct)}%</b><span>protein</span>` : '<span>No label yet</span>'}</span></button>`;
let sid = 0;
function attachSearch(form, opt = {}) {
  const input = form.querySelector('input'), box = form.querySelector('.drop');
  const limit = opt.limit || 6, uid = 'cps' + (++sid);
  let rows = [], all = [], on = -1, tq;
  box.id = uid; box.setAttribute('role', 'listbox');
  input.setAttribute('role', 'combobox'); input.setAttribute('aria-autocomplete', 'list'); input.setAttribute('aria-controls', uid); input.setAttribute('aria-expanded', 'false');
  input.autocomplete = 'off'; input.setAttribute('enterkeyhint', 'search');
  const show = () => { box.hidden = false; input.setAttribute('aria-expanded', 'true'); };
  const close = () => { box.hidden = true; on = -1; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); };
  const pick = r => { if (!opt.inline) close(); input.blur(); addRecent(input.value); track('search_pick', {query: input.value.trim().slice(0, 80), product_id: r.id, where: 'dropdown'}); (opt.onPick || (x => openSheet(x.id, {from: 'search'})))(r); };
  let emptyD, dsort = 'rel';
  function render(settled) {
    const q = input.value.trim();
    if (!q) {
      rows = []; all = [];
      if (opt.inline) { close(); return; }
      const rec = recentChips();
      box.innerHTML = opt.hints
        ? `${rec ? `<div class="hh hhr"><b>Recent searches</b><button type="button" class="linkb" data-clrrec>Clear</button></div><div class="dchips drec">${rec}</div>` : ''}<div class="hh"${rec ? ' style="padding-top:12px"' : ''}><b>Ask it like you’d ask a friend</b><small>Tap one to try it</small></div>${exampleRows()}
          <div class="hh" style="padding-top:12px"><b>Or jump to a shelf</b></div><div class="dchips">${HINT_CATS.filter(c => cats.some(x => x.c === c)).map(c => `<button type="button" data-hcat="${esc(c)}">${esc(c === 'Bars' ? 'Protein bars' : catLabel(c))}</button>`).join('')}</div>`
        : `<div class="dsug">Try</div><div class="dchips">${TRY.map(t => `<button type="button" data-try="${esc(t)}">${esc(t)}</button>`).join('')}</div>`;
      show(); return;
    }
    if (!P.length) { rows = []; all = []; box.innerHTML = '<p class="dnone">Loading products…</p>'; show(); ready.then(render); return; }
    const live = opt.hints ? liveSearch(input.value) : {rows: search(q), sugg: []};
    all = opt.hints ? sortRows(live.rows, dsort, q) : live.rows; rows = all.slice(0, limit); on = -1;
    const sg = opt.hints ? suggRows(live.sugg.slice(0, 3), lastTok(input.value)) : '';
    clearTimeout(emptyD);
    if (!rows.length && opt.hints && (q.length < 3 || !settled)) {
      if (sg) { box.innerHTML = `<div class="sgl">${sg}</div>`; show(); }
      else if (q.length >= 3) emptyD = setTimeout(() => render(true), 700);
      return;
    }
    const und = opt.hints ? filtersLine(parseQuery(q)) : '';
    box.innerHTML = rows.length
      ? (opt.hints ? sg + sortChips(dsort) : '') + und + (opt.hints ? `<div class="dgrid">${rows.map(card).join('')}</div>` : rows.map((r, i) => resultRow(r, i, uid)).join(''))
        + (all.length > limit ? `<button type="button" class="dall" data-allq>See all ${nf(all.length)} results</button>` : '')
      : (() => { const sim = opt.hints ? similarTo(q).slice(0, 4) : []; return `<div class="dnone"><b>We don’t have “${esc(q)}” yet.</b><div data-reqbox><button class="linkb" type="button" data-req="${esc(q)}">Request this product</button></div></div>${sim.length ? `<div class="hh"><b>Similar products</b></div><div class="dgrid">${sim.map(card).join('')}</div>` : ''}`; })();
    show();
    clearTimeout(tq); tq = setTimeout(() => track('search_performed', {query: q.slice(0, 80), results: all.length, zero_results: !all.length, where: 'dropdown'}), 1200);
  }
  const hi = () => { const items = box.querySelectorAll('.dr[data-i], .dgrid .pc'); items.forEach((b, i) => b.classList.toggle('on', i === on)); if (on >= 0 && items[on]) { if (items[on].id) input.setAttribute('aria-activedescendant', items[on].id); items[on].scrollIntoView({block: 'nearest'}); } };
  input.addEventListener('input', () => render(false));
  input.addEventListener('focus', () => { if (opt.screen && isPhone()) return; if (!opt.inline || input.value.trim()) render(); });
  if (opt.screen) {
    const mode = () => { input.readOnly = isPhone(); if (isPhone()) close(); };
    mode(); matchMedia('(max-width: 759px)').addEventListener('change', mode);
    input.addEventListener('click', () => { if (isPhone()) openSearch(input.value); });
  }
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' && rows.length) { e.preventDefault(); on = (on + 1) % rows.length; hi(); }
    else if (e.key === 'ArrowUp' && rows.length) { e.preventDefault(); on = on <= 0 ? rows.length - 1 : on - 1; hi(); }
    else if (e.key === 'Enter' && on >= 0) { e.preventDefault(); pick(rows[on]); }
    else if (e.key === 'Escape' && !box.hidden) { e.preventDefault(); close(); }
  });
  box.addEventListener('mousedown', e => { if (e.target.closest('button')) e.preventDefault(); });
  box.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.i != null) pick(rows[+b.dataset.i]);
    else if (b.dataset.pid) { const hit = rows.find(r => r.id === b.dataset.pid); if (hit) { pick(hit); return; } close(); input.blur(); openSheet(b.dataset.pid, {from: 'similar'}); }
    else if (b.dataset.try) { input.value = b.dataset.try; input.dispatchEvent(new Event('change')); render(true); input.focus(); track(tryKind(b), {query: b.dataset.try.trim(), where: 'dropdown'}); }
    else if (b.dataset.hcat) { close(); input.blur(); openList({cat: b.dataset.hcat, from: 'search_hint'}); }
    else if (b.hasAttribute('data-clrrec')) { store.set('cp-recent', []); render(); input.focus(); track('search_recent_cleared', {where: 'dropdown'}); }
    else if (b.hasAttribute('data-allq')) { const q = input.value.trim(); addRecent(q); close(); openList(dsort === 'rel' ? {q} : {q, sort: dsort}); }
    else if (b.dataset.ssort) { dsort = b.dataset.ssort; render(true); input.focus(); track('filter_changed', {filter: 'sort', value: dsort, where: 'dropdown', query: input.value.trim().slice(0, 80)}); }
  });
  form.addEventListener('submit', e => {
    e.preventDefault();
    if (opt.screen && isPhone()) { openSearch(input.value); return; }
    const q = input.value.trim();
    if (!q) { input.focus(); return; }
    if (opt.onSubmit) { opt.onSubmit(q, all); return; }
    if (rows.length === 1) { pick(rows[0]); return; }
    addRecent(q); close(); input.blur(); openList({q});
  });
  /* composedPath, not contains: a tapped suggestion is already replaced by results when this runs */
  if (!opt.inline) document.addEventListener('click', e => { if (!e.composedPath().includes(form)) close(); });
  return {render, close, input};
}

/* ---------- search as you type ----------
   The engine matches word starts only from 4 letters. While a word is still being typed, its start is
   completed from words that appear in product names, brands and shelves, most common first. */
let SUG = [];
function buildSug() {
  const m = new Map();
  P.forEach(r => {
    const seen = new Set();
    (norm(r.nm) + ' ' + norm(r.c)).split(' ').forEach(w => { if (w.length >= 3 && !STOP.has(w) && !/\d/.test(w) && !seen.has(w)) { seen.add(w); m.set(w, (m.get(w) || 0) + 1); } });
    const b = norm(r.b); if (b && !seen.has(b)) m.set(b, (m.get(b) || 0) + 1);
  });
  const best = new Map();   // one spelling per word: "chips" and "chip" count together
  m.forEach((n, t) => { const k = t.includes(' ') ? t : stem(t), cur = best.get(k); best.set(k, cur ? {t: cur.n >= n ? cur.t : t, n: cur.n + n} : {t, n}); });
  SUG = [...best.values()].filter(x => x.n >= 2).sort((a, b) => b.n - a.n);
}
function completions(tok, n = 4) {
  tok = tok.toLowerCase(); const out = [];
  for (const x of SUG) { if (x.t !== tok && (x.t.startsWith(tok) || x.t.includes(' ' + tok))) { out.push(x.t); if (out.length >= n + 2) break; } }
  return out.filter(t => !out.some(u => u !== t && u.startsWith(t))).slice(0, n);   // "choco" goes when "chocolate" is there
}
function liveSearch(raw) {
  const q = (raw || '').trim(); if (!q) return {rows: [], sugg: []};
  let rows = search(q);
  const toks = q.split(/\s+/), last = toks[toks.length - 1].toLowerCase(), head = toks.slice(0, -1).join(' ');
  let sugg = [];
  if (!/\s$/.test(raw) && /^[a-z]+$/.test(last)) {
    const comps = completions(last);
    sugg = comps.map(w => (head ? head + ' ' : '') + w);
    if (last.length < 4 || !rows.length) {
      const seen = new Set(rows.map(r => r.id));
      sugg.slice(0, 3).forEach(sq => search(sq).forEach(r => { if (!seen.has(r.id)) { seen.add(r.id); rows.push(r); } }));
      rows = fullFirst(rows);
    }
  }
  return {rows, sugg};
}
/* sort chips for live results (same four as the product list) */
const SORT_CHIPS = [['rel', 'Best match'], ['dens', 'Leanest'], ['c10', 'Cheapest protein'], ['ks', 'Fewest kcal']];
const sortChips = cur => `<div class="schips" role="group" aria-label="Sort">${SORT_CHIPS.map(([k, l]) => `<button type="button" data-ssort="${k}" aria-pressed="${cur === k}">${l}</button>`).join('')}</div>`;
function sortRows(rows, sort, q) {
  if (!sort || sort === 'rel') return rows;
  const a = rows.slice().sort(SORTS[sort]);
  return fullFirst(wantsNV(q, parseQuery(q).C) ? a : vegFirst(a));
}
/* suggestion rows: the typed part plain, the rest bold */
const suggRows = (sugg, typed) => sugg.map(t => { const i = t.toLowerCase().lastIndexOf(typed.toLowerCase()); const pre = i >= 0 ? t.slice(0, i + typed.length) : ''; return `<button class="sgr" type="button" data-try="${esc(t)} ">${SI}<span>${esc(pre)}<b>${esc(t.slice(pre.length))}</b></span></button>`; }).join('');
const tryKind = b => b.classList.contains('sgr') ? 'search_suggestion_tapped' : b.closest('.sschips, .drec') ? 'search_recent_tapped' : 'search_example_tapped';
const lastTok = raw => ((raw || '').trim().split(/\s+/).pop() || '');

/* ---------- rotating placeholder: "Search" + an example that slides up every few seconds ---------- */
const PH_WORDS = ['chocolate bar under 200 kcal', 'Yoga Bar', 'Greek yogurt', 'chips under ₹50', 'high protein curd', 'makhana', '20 g protein drink', 'peanut butter', 'Amul lassi', 'lean bar under ₹100'];
const phItem = k => k % (PH_WORDS.length + 1) === 0 ? `${TOTAL} products` : `“${PH_WORDS[(k % (PH_WORDS.length + 1)) - 1]}”`;
function rotatePlaceholder(input) {
  if (!input || input._rph) return; input._rph = true;
  const form = input.parentNode;
  input.removeAttribute('data-okn-ph'); input.placeholder = '';
  if (!input.getAttribute('aria-label') && !form.querySelector('label')) input.setAttribute('aria-label', 'Search products');
  const ph = document.createElement('span');
  ph.className = 'rph'; ph.setAttribute('aria-hidden', 'true');
  ph.innerHTML = '<span class="rph-s">Search&nbsp;</span><span class="rph-w"><i></i></span>';
  form.appendChild(ph);
  const word = ph.querySelector('i');
  let k = 0; word.textContent = phItem(k);
  const place = () => {
    const cs = getComputedStyle(input), pl = parseFloat(cs.paddingLeft) + parseFloat(cs.borderLeftWidth), pr = parseFloat(cs.paddingRight) + parseFloat(cs.borderRightWidth);
    Object.assign(ph.style, {left: input.offsetLeft + pl + 'px', top: input.offsetTop + 'px', height: input.offsetHeight + 'px', width: Math.max(0, input.offsetWidth - pl - pr) + 'px', fontSize: cs.fontSize});
  };
  const sync = () => form.classList.toggle('has-text', !!input.value);
  place(); sync();
  new ResizeObserver(place).observe(input);
  input.addEventListener('input', sync);
  input.addEventListener('change', sync);
  setInterval(() => {
    if (document.hidden || input.value || !input.offsetParent) return;
    k++;
    if (reduce) { word.textContent = phItem(k); return; }
    word.classList.add('up');
    setTimeout(() => { word.classList.remove('up'); word.classList.add('down'); word.textContent = phItem(k); void word.offsetWidth; word.classList.remove('down'); }, 320);
  }, 2600);
  return {sync};
}

/* ---------- nothing found ---------- */
function similarTo(q) {
  const words = ((q || '').toLowerCase().match(/[a-z0-9]+/g) || []).filter(w => w.length >= 3), seen = new Set(), out = [];
  words.forEach(w => search(w).forEach(r => { if (full(r) && r.im && !seen.has(r.id)) { seen.add(r.id); out.push(r); } }));
  return out.slice(0, 6);
}
function popular() {
  const seen = new Set(), out = [];
  P.filter(r => full(r) && r.im && !r.nv && r.pr === 'ready').sort((a, b) => (b.sc ?? 0) - (a.sc ?? 0))
    .forEach(r => { if (out.length < 6 && !seen.has(r.b)) { seen.add(r.b); out.push(r); } });
  return out;
}
function emptyHTML(q) {
  const sim = similarTo(q), rows = sim.length ? sim : popular();
  return `<div class="empty"><h3>We don’t have “${esc(q)}” yet</h3><p>Check the spelling, or ask us to add it.</p><div data-reqbox><button class="ereq" type="button" data-req="${esc(q)}">Request this product</button></div></div>
    ${rows.length ? `<div class="ssh2"><h3>${sim.length ? 'Similar products' : 'Popular right now'}</h3></div><div class="lgrid">${rows.map(card).join('')}</div>` : ''}`;
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-req]'); if (!b) return;
  e.stopPropagation();
  track('product_requested', {query: b.dataset.req.slice(0, 80)});
  b.closest('[data-reqbox]').innerHTML = `<p class="ethanks">Thanks! We’ll look for “${esc(b.dataset.req)}”.</p>`;
}, true);

/* ---------- full-screen search on phones, like Blinkit: opens with the keyboard up ---------- */
function buildSearch() {
  document.body.insertAdjacentHTML('beforeend', `<section id="cp-search" role="dialog" aria-modal="true" aria-label="Search" data-sec="search_screen">
    <div class="ssh"><div class="wrap sshr"><button class="ib sback" type="button" aria-label="Back">${I.back}</button><form id="cp-ssf" role="search"><label class="sr" for="cp-ssq">Search products</label><input id="cp-ssq" type="search" placeholder="Search products" data-okn-ph="Search {n} products" autocomplete="off" enterkeyhint="search"></form></div></div>
    <div class="wrap ssb" id="cp-ssb"></div></section>`);
  const inp = $('#cp-ssq');
  const rp = rotatePlaceholder(inp);
  let tq;
  $('#cp-search .sback').addEventListener('click', closeTop);
  inp.addEventListener('input', () => { renderScreen(false); clearTimeout(tq); const q = inp.value.trim(); if (q) tq = setTimeout(() => { const n = liveSearch(inp.value).rows.length; track('search_performed', {query: q.slice(0, 80), results: n, zero_results: !n, where: 'search_screen'}); }, 1200); });
  $('#cp-ssf').addEventListener('submit', e => { e.preventDefault(); const q = inp.value.trim(); if (!q) return; addRecent(q); inp.blur(); openList(SSORT === 'rel' ? {q} : {q, sort: SSORT}); });
  $('#cp-ssb').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.try != null) { inp.value = b.dataset.try; inp.dispatchEvent(new Event('change')); renderScreen(true); inp.focus(); track(tryKind(b), {query: b.dataset.try.trim(), where: 'search_screen'}); }
    else if (b.dataset.hcat) { inp.blur(); openList({cat: b.dataset.hcat, from: 'search_hint'}); }
    else if (b.hasAttribute('data-clrrec')) { store.set('cp-recent', []); renderScreen(); track('search_recent_cleared', {where: 'search_screen'}); }
    else if (b.hasAttribute('data-allq')) { const q = inp.value.trim(); addRecent(q); inp.blur(); openList(SSORT === 'rel' ? {q} : {q, sort: SSORT}); }
    else if (b.dataset.ssort) { SSORT = b.dataset.ssort; inp.blur(); renderScreen(true); track('filter_changed', {filter: 'sort', value: SSORT, where: 'search_screen', query: inp.value.trim().slice(0, 80)}); }
    else if (b.dataset.pid && inp.value.trim()) { addRecent(inp.value); inp.blur(); track('search_pick', {query: inp.value.trim().slice(0, 80), product_id: b.dataset.pid, where: 'search_screen'}); }   // the page-wide handler opens the product
  });
}
let emptyT, SSORT = 'rel';
function renderScreen(settled) {
  const raw = $('#cp-ssq').value, q = raw.trim(), el = $('#cp-ssb');
  clearTimeout(emptyT);
  if (!q) {
    const rec = recentChips();
    el.innerHTML = (rec ? `<div class="ssh2"><h3>Recent searches</h3><button type="button" class="linkb" data-clrrec>Clear</button></div><div class="sschips">${rec}</div>` : '')
      + `<div class="ssh2"><h3>Ask it like you’d ask a friend</h3></div>${exampleRows()}`
      + (cats.length ? `<div class="ssh2"><h3>Shelves</h3></div><div class="sschips">${cats.slice(0, 10).map(x => `<button type="button" data-hcat="${esc(x.c)}">${esc(x.c === 'Bars' ? 'Protein bars' : catLabel(x.c))}</button>`).join('')}</div>` : '');
    return;
  }
  if (!P.length) { el.innerHTML = '<p class="dnone">Loading products…</p>'; ready.then(renderScreen); return; }
  const live = liveSearch(raw), all = sortRows(live.rows, SSORT, q), rows = all.slice(0, 18), sg = suggRows(live.sugg, lastTok(raw));
  if (!rows.length) {
    if (q.length < 3 || !settled) {   // still typing: keep what's on screen, decide after a short pause
      if (sg) el.innerHTML = `<div class="sgl">${sg}</div>`;
      else if (q.length >= 3) emptyT = setTimeout(() => renderScreen(true), 700);
      return;
    }
    el.innerHTML = emptyHTML(q); return;
  }
  el.innerHTML = (sg ? `<div class="sgl">${sg}</div>` : '') + sortChips(SSORT) + filtersLine(parseQuery(q))
    + `<div class="lgrid ssgrid">${rows.map(card).join('')}</div>` + (all.length > rows.length ? `<button type="button" class="lmore" data-allq>See all ${nf(all.length)} results</button>` : '');
}
function openSearch(prefill = '') {
  const inp = $('#cp-ssq');
  SSORT = 'rel'; inp.value = prefill || ''; inp.dispatchEvent(new Event('change')); renderScreen(); $('#cp-search').scrollTop = 0;
  if (!stack.includes('search')) pushLayer('search', '#search');
  inp.focus();   // runs inside the tap, so phones bring the keyboard up
  track('search_opened', {prefilled: !!prefill});
}
buildSearch();

/* ---------- page chrome built once the data is in ---------- */
function footer() {
  const el = document.getElementById('ft'); if (!el) return;
  const test = /^v\d$/.test(VER), home = !test && VER !== 'map';
  el.className = 'ft';
  el.innerHTML = `<div class="wrap"><p>Calorie Paglu compares ${TOTAL} high-protein packaged foods sold in India by how much of their calories come from protein, and what that protein costs.</p>
    <nav><a href="${document.getElementById('method') ? '#method' : ROOT + '#method'}">How it’s scored</a>${home ? `<a href="${ROOT}map/">Protein map</a>` : `<a href="${ROOT}">Home</a>`}<a href="https://www.instagram.com/caloriepaglu/" target="_blank" rel="noopener">Instagram</a><button type="button" class="linkb" data-fbopen>Send feedback</button></nav>
    <div class="ffb" data-fbo hidden></div>
    <p class="fine">Not medical or nutrition advice. We count visits and clicks anonymously to improve the site. No sign-up, no ads.</p>
    ${test ? `<p class="lab">Test designs:${['v3', 'v4', 'v5', 'v6'].map(v => `<a href="${ROOT}${v}/"${v === VER ? ' aria-current="page"' : ''}>${v}</a>`).join('')}</p>` : ''}</div>`;
  el.addEventListener('click', e => {
    const box = el.querySelector('[data-fbo]');
    if (e.target.closest('[data-fbopen]')) {
      box.hidden = false;
      box.innerHTML = '<b>What should we fix or add?</b><textarea rows="3" maxlength="800" placeholder="Anything: a missing product, a wrong number, an idea…"></textarea><button class="sfbs" type="button" data-fbsendopen disabled>Send</button>';
      box.querySelector('textarea').addEventListener('input', ev => { box.querySelector('[data-fbsendopen]').disabled = !ev.target.value.trim(); });
      box.querySelector('textarea').focus(); track('feedback_prompt_shown', {prompt: 'open'}); return;
    }
    if (e.target.closest('[data-fbsendopen]')) { track('feedback_submitted', {feedback_type: 'open', message: box.querySelector('textarea').value.trim()}); box.innerHTML = '<b>Thanks! We read every message.</b>'; }
  });
}
function build() {
  document.body.insertAdjacentHTML('beforeend', `<div id="cp-scrim"></div>
  <aside id="cp-sheet" role="dialog" aria-modal="true" aria-labelledby="cp-st"><div class="cp-grab"><button class="cp-x" type="button" aria-label="Close">${I.x}</button></div><div id="cp-sb"></div></aside>
  <section id="cp-list" role="dialog" aria-modal="true" aria-label="Products" data-sec="list">
    <div class="lt"><div class="wrap ltr"><button class="ib lback" type="button" aria-label="Back">${I.back}</button><form id="cp-lf" role="search"><label class="sr" for="cp-lq">Search products</label><input id="cp-lq" type="search" placeholder="Search ${TOTAL} products" autocomplete="off" enterkeyhint="search"></form></div>
    <div class="lcats" id="cp-lc"></div></div>
    <div class="wrap"><div class="lhd"><div><h2 id="cp-lh"></h2><p id="cp-ln"></p></div><div class="lsort" id="cp-ls" role="group" aria-label="Sort"></div></div><div class="lgrid" id="cp-lg"></div><button class="lmore" id="cp-lm" type="button">Show more</button></div>
  </section>`);
  rotatePlaceholder($('#cp-lq'));
  $('#cp-scrim').addEventListener('click', closeTop);
  $('#cp-sheet .cp-x').addEventListener('click', closeTop);
  $('#cp-list .lback').addEventListener('click', closeTop);
  $('#cp-lm').addEventListener('click', () => { L.shown += 24; renderList(); track('list_show_more', {shown: L.shown, category: L.cat, query: L.q || null}); });
  $('#cp-lg').addEventListener('click', e => { const b = e.target.closest('[data-lcat]'); if (b) { L.cat = b.dataset.lcat; L.shown = 24; renderList(true); } });
  let lt;
  $('#cp-lq').addEventListener('input', e => { clearTimeout(lt); lt = setTimeout(() => { const q = e.target.value.trim(); if (q !== L.q) L.cat = 'All'; L.q = q; if (q) track('search_performed', {query: q.slice(0, 80), results: search(q).length, zero_results: !search(q).length, where: 'list'}); L.sort = q ? 'rel' : (L.sort === 'rel' ? 'dens' : L.sort); L.shown = 24; renderList(); }, 200); });
  $('#cp-lf').addEventListener('submit', e => { e.preventDefault(); $('#cp-lq').blur(); });
  $('#cp-lc').addEventListener('click', e => {
    const b = e.target.closest('[data-lcat]'); if (!b) return;
    const row = $('#cp-lc'), x = row.scrollLeft;
    L.cat = b.dataset.lcat; L.shown = 24; renderList(true); row.scrollLeft = x; $('#cp-list').scrollTop = 0;
    track('filter_changed', {filter: 'category', value: L.cat, where: 'list', query: L.q || null});
  });
  /* mouse wheel scrolls the filter row sideways on desktop */
  $('#cp-lc').addEventListener('wheel', e => { const row = e.currentTarget; if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && row.scrollWidth > row.clientWidth) { row.scrollLeft += e.deltaY; e.preventDefault(); } }, {passive: false});
  $('#cp-ls').addEventListener('click', e => { const b = e.target.closest('[data-lsort]'); if (b) { L.sort = b.dataset.lsort; L.shown = 24; renderList(true); track('filter_changed', {filter: 'sort', value: L.sort, where: 'list', category: L.cat, query: L.q || null}); } });
  $('#cp-sb').addEventListener('click', e => {
    const s = e.target.closest('[data-swap]'); if (s) { track('leaner_swap_clicked', {product_id: s.dataset.swap, from_product: viewing && viewing.id}); openSheet(s.dataset.swap, {from: 'swap'}); return; }
    const a = e.target.closest('[data-shop]'); if (a) { const r = byId[($('#cp-sb [data-fbp]') || {}).dataset?.fbp], o = r && (r.offs || []).find(x => x.p === a.dataset.shop); track('shop_link_clicked', {product_id: r && r.id, brand: r && r.b, product_name: r && r.nm, category: r && r.c, platform: a.dataset.shop, price: o ? o.pr : null, best_value: !!a.closest('.sbuy') && !!a.closest('.sbuy').querySelector('.sbest'), price_known: !!o}); return; }
    const pc = e.target.closest('[data-pid]'); if (pc) { openSheet(pc.dataset.pid, {from: 'alternative'}); return; }
    const box = e.target.closest('[data-fbp]'); if (!box) return;
    if (e.target.closest('[data-fbwrong]')) {
      box.innerHTML = `<b>What looks wrong?</b><div class="sfbk">${ISSUE.map(([k, l]) => `<button type="button" data-fbk="${k}" aria-pressed="false">${l}</button>`).join('')}</div><textarea rows="2" maxlength="500" placeholder="Optional: what should it say? A link helps."></textarea><button class="sfbs" type="button" data-fbsend disabled>Send</button>`;
      track('feedback_prompt_shown', {prompt: 'product_issue', product_id: box.dataset.fbp}); return;
    }
    const k = e.target.closest('[data-fbk]');
    if (k) { k.setAttribute('aria-pressed', k.getAttribute('aria-pressed') !== 'true'); box.querySelector('[data-fbsend]').disabled = !box.querySelector('[data-fbk][aria-pressed=true]'); return; }
    if (e.target.closest('[data-fbsend]')) {
      const r = byId[box.dataset.fbp];
      track('feedback_submitted', {feedback_type: 'product_issue', product_id: r.id, brand: r.b, product_name: r.nm, category: r.c, issue: [...box.querySelectorAll('[data-fbk][aria-pressed=true]')].map(b => b.dataset.fbk).join(','), message: box.querySelector('textarea').value.trim()});
      box.innerHTML = '<b>Thanks! We’ll re-check this product.</b>';
    }
  });
  /* anywhere on the page: product tiles, shelf buttons, "see all" */
  document.addEventListener('click', e => {
    if (e.target.closest('.drop, #cp-sb')) return;
    const sec = el => { const s2 = el.closest('[data-sec]'); return s2 ? s2.dataset.sec : ''; };
    const p = e.target.closest('[data-pid]'); if (p) { openSheet(p.dataset.pid, {from: p.dataset.from || sec(p) || 'tile', pos: [...p.parentNode.children].indexOf(p) + 1}); return; }
    const c = e.target.closest('[data-cat]'); if (c) { openList({cat: c.dataset.cat, from: sec(c) || 'page'}); return; }
    const l = e.target.closest('[data-list]'); if (l) openList({from: sec(l) || 'see_all'});
  });
  footer();
}

const ready = (async () => {
  const res = await fetch(ROOT + 'products.json', {cache: 'no-cache'});
  P = await res.json();
  P.forEach(r => {
    r.ps_src = r.ps;
    r.pct = r.ok ? r.dens * 4 : null;
    r.ps = r.ok ? r.n.pro * r.sv / 100 : null;
    r.ks = r.ok ? r.n.kcal * r.sv / 100 : null;
    byId[r.id] = r;
  });
  P.forEach(r => (r.alias || []).forEach(a => { byId[a] = byId[a] || r; }));  // merged duplicates: old #p- links still open
  P.forEach(indexProduct);
  buildSug();
  okN = P.filter(full).length;
  const cnt = {};
  P.forEach(r => { if (full(r)) cnt[r.c] = (cnt[r.c] || 0) + 1; });
  cats = CAT_ORDER.filter(c => c !== 'Other' && cnt[c] >= 5).map(c => ({c, n: cnt[c]}));
  document.querySelectorAll('[data-okn]').forEach(el => { el.textContent = TOTAL; });
  document.querySelectorAll('[data-okn-ph]').forEach(el => { el.placeholder = el.dataset.oknPh.replace('{n}', TOTAL); });
  document.querySelectorAll('.rph-w i').forEach(i => { if (/ products$/.test(i.textContent)) i.textContent = phItem(0); });
  build();
  const h = location.hash, clean = () => history.replaceState(null, '', location.pathname + location.search);
  const sw = h.match(/^#swap-(.+)$/);
  if (h.startsWith('#p-') && byId[h.slice(3)]) { clean(); openSheet(h.slice(3), {from: 'link'}); }
  else if (sw && byId[sw[1]]) { clean(); openSheet(sw[1], {from: 'link'}); }
  else if (['#all', '#browse', '#rank', '#aisles'].includes(h)) { clean(); openList({}); }
  else if (['#map-sec', '#fullmap'].includes(h)) location.replace(ROOT + 'map/');
  else if (['#search', '#swap'].includes(h)) clean();
})();
ready.then(() => track('catalog_loaded', {products: P.length, scored: okN})).catch(() => {});
ready.catch(err => { track('catalog_load_failed', {error: String(err).slice(0, 200)}); const m = document.getElementById('loadfail'); if (m) m.hidden = false; });

/* product by id, only if it has a scored label (curated picks fall back gracefully if one is missing) */
const get = id => { const r = byId[id] || (P.length ? null : (typeof CP_SEED !== 'undefined' ? CP_SEED : {})[id]); return r && r.ok ? r : null; };
const pickIds = ids => ids.map(get).filter(r => r && r.c10);

return {ready, get, pickIds, all: () => P, okN: () => okN, cats: () => cats, search, swapFor, openSheet, openList, openSearch, isPhone, attachSearch, rotatePlaceholder,
  full, img, badge, vd, card, pserv, short, count, reduce, tone, grade, cword, per10, claim, noun, catLabel, esc, f1, nf, inr0, track};
})();
