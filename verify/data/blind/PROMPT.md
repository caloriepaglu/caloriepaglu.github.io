# Checker B: blind label read

You are an independent checker for a food-comparison website. You do NOT get the website's numbers, on purpose:
read the pack yourself and report exactly what it says. Accuracy over speed. Never guess a number.

Input: `verify/data/blind/batchNN.json` in the repo `/Users/anshul/Documents/caloriepaglu` (paths in the file are relative to that repo).
Each item has: id, brand, name, variant (flavour), category, unit (g or ml), `label_image_files` (local images; open them with the Read tool),
`label_image_urls` (where they came from), `listing_pages` (shop pages of the product).

For every item:
1. Open each label image. Decide whether it shows THIS product and THIS flavour (brand, product line and flavour on the pack or panel).
   A shop gallery can contain another flavour's panel: if the panel does not name the flavour, say so.
2. If no local image shows this product's nutrition panel, look for one yourself: the brand's own product page or a shop listing
   (WebFetch / WebSearch). Never use price trackers, news articles, recipe sites or AI summaries. If you find nothing, report `no_panel`.
3. From the panel, read per 100 g (or per 100 ml): energy kcal, protein, total carbohydrate, total sugars, added sugars, total fat,
   saturated fat, dietary fibre. If the panel only gives per serving, give per-serving values AND the serving size printed on the
   panel, and leave per-100 empty (do not convert). Leave a field null if the panel does not print it. Never put 0 for "not printed".
   Watch the usual slips: %RDA column, kJ vs kcal, saturated fat vs total fat, per-serving vs per-100 columns.
4. Read the serving size printed on the pack (e.g. "1 bar = 60 g", "serving size 30 g") and the net quantity and MRP if visible.
5. Ingredients: does the ingredient list contain milk or milk solids, cheese, cream, butter (not cocoa/cacao/peanut butter), ghee, whey,
   casein, lactose, yogurt, egg, honey, gelatin? List the ones present. Does it contain sugar, jaggery, glucose/invert/corn syrup,
   honey, dextrose (added sugars)? List them. Say `not visible` if the list is not in any image.
6. Note anything odd (two different panels for the same product, a panel that contradicts itself, calories that do not add up).

Write `verify/data/blind/resultNN.json` (same NN as the batch): a JSON list, one object per item:
{"id", "panel_found": "yes|no_panel|other_product|other_flavour|unreadable",
 "panel_source": "<file or URL you read>", "flavour_on_panel": "<text or null>",
 "per100": {"kcal","pro","carb","sug","asug","fat","sfat","fib"} or null,
 "per_serving": {"size_g","kcal","pro","carb","sug","asug","fat","sfat","fib"} or null,
 "serving_on_pack": "<text or null>", "net_qty": "<text or null>", "mrp": "<text or null>",
 "animal_ingredients": [...] or "not visible", "added_sugars": [...] or "not visible",
 "confidence": "high|medium|low", "notes": "<short>"}

Write the file once at the end (valid JSON). Reply with one line: how many items had a readable panel.
