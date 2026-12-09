# PLAN — Address Validator fixes (Kapil's report, 09.12.2026)

Status: **implemented and tested locally (09.12.2026); not committed, not deployed.** Deploy (`mapps code:push`) and the data cleanup each need a separate explicit go.

Decisions taken (my recommended defaults, the user said "correct all of the issues"): user values win on 5094089644 / 5108088472 / 5099246179; empty Province stays empty there; mismatches are visible in the logs only on 5094089644 (it has no status column).

**Deviations from the draft below, after implementing:**
- `state_language` stays `en` on the original board 5063711037 (unchanged behaviour; nobody reported a problem there). It is `de` only on the three vendor/dev boards.
- The City in the Validate query and the city check apply to the `user_values_win` boards only. On 5063711037/5090777446 the City is an output HERE refreshes, so a typed City is no reference there.
- Added on the vendor boards: when a free-text Complete Address has no postcode, the row's own Postcode must agree with HERE (live HERE put OpenAI Ireland at another Eircode).

**Result:** `pytest` → **1028 passed** (976 before + 52 new in `tests/test_kapil_report.py`). Against **live HERE** (monday faked, no board touched), Kapil's five rows in both modes write only Lat/Lng/pin, and every typed value stays. Stiebling's and Messink's stale Complete Address is rebuilt to exactly the value originally entered. OpenAI Ireland is untouched.

**Cleanup warning:** a stale Complete Address (e.g. Stiebling's `…10, 44625, Herne, Herne, North Rhine-Westphalia…`) is a 6-part text, so if *Fill* runs on it, the new rule treats it as typed and copies `10` and `Herne` into Line 1 / Province. Restore those texts (§6, step 4) before anyone edits them, or trigger *Validate* (edit Line 1 or Postcode), which rebuilds them correctly.

Scope: `app/features/address_validator/` (Company Management app 11727119, blocks *Fill address* → `/address-validator/fill` and *Validate address* → `/address-validator/validate`).
Board in the report: **✅Sandbox Address Master Board `5094089644`**.

**Feature blocks: no new blocks are needed.** The two existing blocks and routes stay as they are. All fixes are in the service logic and per-board config, and the board automations stay the same.

Baseline: `pytest` → **976 passed** (Python 3.12, a fresh venv built from `requirements-dev.txt`. The repo's `.venv` is Python 3.9, which can't install `fastapi==0.142.2`, so it can't run the suite.)

---

## 1. What actually happened (evidence)

Taken from the board activity log for items 3276450969 (EVB), 3276440969 (Gebauer), 3276452461 (Deutsche Post), 3276455458 (O H A), 3288476247 (Prüfwerk), 3405081326 (Stiebling) and 3405084354 (Messink).

1. Kapil enters **all address columns at once**: Address Line 1, Postcode, City, Province, State, Land, Country and Complete Address, all within ~0.1 s. That fires **three** validator runs on the same item at the same moment: Validate (Line 1), Validate (Postcode) and Fill (Complete Address).
2. About 5 s later the app writes Address Line 2, City, Province, State, **Land**, Lat/Lng, Location and **Complete Address**. Writing Complete Address means **Validate mode** made the write, because Fill mode never writes that column.
3. About 2 min later Kapil reverts City, Province, State, Land and Line 2 by hand. He does not revert Complete Address, because that column is a trigger (issue 9).
4. **Every write — Kapil's and the app's — is logged as the same monday user, "IPM Software" (72183924).** The activity log can't tell them apart, and a guard like "ignore changes made by the app's user" is impossible.

An unreported issue shows up the same way: the app overwrites **Land** `Germany` with `Deutschland` (HERE's German country name) on every row, and Kapil reverts it each time. That is one more BC round per row.

## 2. Root cause per issue

| # | Issue | Root cause in code |
|---|---|---|
| 1 | Wrong city (EVB → "Eschenbach") | Validate mode queries HERE with `"{Line 1}, {Postcode}"` only, without the City ([service.py `process_from_fields`](app/features/address_validator/service.py)). **Nothing compares HERE's city with the row's City.** Fill mode does include the city (`parse_full_address`), which is why only Validate went wrong. **Verified against live HERE (09.12):** `Zillenhardtstraße 46, 73037` → city `Eschenbach`, district `Eschenbach`. With the city, `Zillenhardtstraße 46, 73037 Göppingen` → city `Göppingen`, district `Eschenbach`. Both give the same coordinates (48.6667, 9.6823, interpolated), so the pin was right and only the city name was wrong. |
| 2 | District written into Address Line 2 | Deliberate since the Nov port: `map_here_item` puts HERE `district` (Ortsteil) into `address_line_2`, written when the column is empty ([here.py:162](app/features/address_validator/here.py#L162), `FILL_IF_EMPTY_FIELDS`). Line 2 maps to BC "Address 2", so this is wrong data. |
| 3 | State in English | `STATE_EN` translates every state for every board ([here.py:23](app/features/address_validator/here.py#L23)). Baden-Württemberg/Hamburg/Berlin… are spelled the same in both languages, hence the "mixed" result. **The boards really differ**: 5090777446 (replica) uses English (`Saxony`, `Thuringia`), while 5063711037, 5094089644 and 5108088472 use German (`Sachsen-Anhalt`, `Nordrhein-Westfalen`). So this must be **per board**, not a global switch. |
| 4 | Province shortened | HERE `county` is the bare name (`Solingen`, `Göppingen`, `Weiden in der Oberpfalz`). HERE has no "Kreisfreie Stadt" / "Landkreis" prefix, and the board's own values aren't uniform either (`Kreisfreie Stadt X`, `Kreis Herford`, `Rheinisch-Bergischer Kreis`, `Köln, Stadt`, `Frankfurt am Main`). `build_updates` overwrites whenever the value differs. |
| 5 | Complete Address rewritten in its own format | Validate mode always writes `compose_full_address(HERE result)`: HERE's street line, HERE city, HERE county (short), the English state and HERE's country. City repeats when city = county (Hamburg, Solingen, Essen). Casing: `keep_house_number` treats `30a` and HERE's `30A` as the same number and returns `None`, so **HERE's** spelling `30A` is used ([here.py:109](app/features/address_validator/here.py#L109)). |
| 6 | House-number ranges cut, not consistently | **Already fixed** in `9ec07fa` (2 Dec, `keep_house_number`). Stiebling and Messink ran on 2 Dec 05:26 UTC, *before* that commit (13:41 UTC), and were never re-run. Gebauer on 09.12 kept `8-10`, which shows the fix is live. What remains is **stale data** on those two rows, plus the casing bug from #5. |
| 7 | Changes go to BC before they can be corrected | Every column the app writes fires its own BC webhook. It can't be batched from our side. The only lever is **writing less**: never overwrite a value a person entered. |
| 9 | Complete Address cannot be corrected | Correcting Complete Address runs **Fill**, which overwrites City/Province/State/Land/Line 2 (and Line 1's casing) from HERE. The next Line 1 / Postcode edit — or the echo of Fill's Line 1 write, whenever it reaches another instance or arrives after the 2-min in-memory guard — runs **Validate**, which rewrites Complete Address from HERE again. "Diff-only" doesn't stop it, because HERE's composed text always differs from the user's. |
| 10 | Non-German addresses untouched | Expected. `COUNTRY_CODES` has no Ireland/China, so HERE searches worldwide, finds no match or a postcode mismatch, and the item ends as Stuck. Board 5094089644 has no status column, so Stuck is silent (logs only). Kapil is fine with this, so **no change**. |

## 3. The fix — one principle

> **What a person typed wins. HERE only fills empty columns, supplies coordinates and the country flag, and flags disagreements. It never replaces a filled value.**

That single rule covers issues 1, 3, 4, 5, 7 and 9, plus the Land overwrite. Concretely:

### 3.1 Validate mode (Line 1 / Postcode changed)
- **Query includes the City** when it is filled: `"{Line 1}, {Postcode} {City}"` (same shape as Fill mode).
- **City check** next to the postcode check. HERE agrees when its `city` or `district` equals the row's City, ignoring case and diacritics, or one contains the other (`Weiden` ⊂ `Weiden in der Oberpfalz`). On disagreement, treat it like a postcode mismatch: **write nothing except Stuck** (where the board has a status column). No coordinates either, because they belong to the wrong place.
- City, Province, State and Land are **written only when empty** (new `FILL_IF_EMPTY` behaviour for those keys on the affected boards). To have the validator refill a column after a move, the user clears it.
- **Complete Address is composed from the row's own values after this run's fills** — the user's Line 1 as typed, Postcode, City, Province, State, then the country in German (`Deutschland`, which the board's Complete Addresses already use), in the board order `Street, Postcode, City, Province, State, Country`. Diff-only: if the parts already match the Complete Address, nothing is written, so there's no BC call and no echo.

### 3.2 Fill mode (Complete Address changed)
- When the Complete Address has the board's 6-part shape (`Street, Postcode, City, Province, State, Country`), **its parts go into the columns as typed**. HERE is used only to verify (postcode + city check), for Lat/Lng/Location/flag, and to fill parts the text lacks. A corrected Complete Address therefore propagates to the columns. The follow-up Validate run (from the Line 1/Postcode write) composes exactly the same text and writes nothing, so the chain ends by itself even without the in-memory guard. **This resolves #9.**
- Free-text Complete Address (not the 6-part shape): HERE fills **empty** columns only.

### 3.3 Specific fixes
- **#2 Address Line 2**: never written on any board. Remove `address_line_2` from both field lists and from the board maps (keep a comment saying why: it is BC "Address 2").
- **#3 State language**: new per-board `state_language` — `de` for 5063711037, 5094089644, 5099246179 and 5108088472; `en` for 5090777446. `STATE_EN` is used only for `en`. It applies only when State is empty and when composing.
- **Land text**: written only when empty, in the board's language. 5094089644 uses `Germany`, so map HERE's `countryCode` → English name for that board rather than writing HERE's `countryName` (`Deutschland`).
- **#4 Province**: never overwritten. Per-board `fill_province`: **off** for the vendor/BC boards 5094089644 and 5108088472, because HERE can't produce "Kreisfreie Stadt X" and a short name sent to BC is worse than an empty one. **On** for the others, which already hold HERE-style short names (`Bautzen`, `Leipzig`).
- **#5 casing**: when the user's house number equals HERE's ignoring case, keep the **user's** spelling.
- **Concurrent runs (paste of all columns)**: add a per-item lock in `service.action`, so the three simultaneous runs execute one after another and the later ones see the earlier writes. The lock is in memory and best-effort; under the new rules a missed lock only causes redundant reads, not wrong writes.

### 3.4 Which boards get the new behaviour
- Pure bug fixes on **all** boards: Line 2, city in query + city check, casing, per-item lock, Complete Address composed from row values.
- "Never overwrite filled City/Province/State/Land" via a per-board flag `user_values_win`. **On** for 5094089644, 5108088472 and 5099246179 (the vendor/BC boards and their dev copy). **Off** for 5063711037 and 5090777446 (current behaviour) until their owners confirm — nobody reported a problem there, and the Address Check status flow on 5090777446 may rely on the refresh.

## 4. Files to change

| File | Change |
|---|---|
| `boards.py` | per-board `state_language`, `country_language`, `fill_province`, `user_values_win`; drop `address_line_2` mappings |
| `here.py` | `map_here_item`: keep raw German state, add `country_code`, stop mapping `address_line_2`; `parse_full_address`: also return province/state/country for the 6-part shape; `keep_house_number`: return the user's spelling on a case-only difference; new `cities_match()` |
| `service.py` | city in the Validate query; city check in both modes; fill-if-empty per board flag; Fill mode writes the parsed parts; `compose_full_address` from the row's final values in board language; per-item lock |
| `README.md` | rules updated (Line 2, languages, user-values-win, how to force a refill: clear the column) |
| `tests/` | see §5 |

No new dependency, route, block or setting.

## 5. Tests to add (fake HERE in `conftest.py`, nothing reaches HERE or a real board)

Each of Kapil's rows becomes a test case with the real values:
- EVB: HERE answers `Eschenbach` for `Zillenhardtstraße 46, 73037` → nothing written, City stays `Göppingen`; with City in the query HERE answers Göppingen → only coordinates and pin written.
- Gebauer / O H A / Deutsche Post / Prüfwerk: fully entered rows → **no** write to City, Province, State, Land, Line 2 or Complete Address; only Lat/Lng/Location.
- Prüfwerk `30a` vs HERE `30A` → `30a` kept everywhere.
- Correcting Complete Address (6-part) → the columns take its parts, the follow-up Validate run writes nothing (the echo chain ends without the guard).
- Empty State on 5094089644 → `Nordrhein-Westfalen`; on 5090777446 → `North Rhine-Westphalia`.
- Empty Province on 5094089644 → stays empty; on 5090777446 → HERE county.
- Line 2 is never written, on any board.
- Concurrent Fill + 2× Validate on one item → serialized, with the same final state as one run.
- Ireland/China rows → unchanged (regression for #10).
- All existing 976 tests still pass. Tests that assert today's overwrite/Line 2 behaviour get updated deliberately and are listed in the PR.

## 6. Rollout

0. **Immediate unblock (no code, board setting — Kapil/Sana's call):** turn **off** the three validator automations on board 5094089644 (Address Line 1 / Postcode / Complete Address changes). Kapil can then enter addresses without the validator rewriting them. Turn them back on after step 3.
1. Implement + tests (on "implement").
2. Deploy to monday code (on a separate explicit go), draft version first if the app allows.
3. Verify on 5094089644 with one German row: enter all columns → only Lat/Lng/Location change; then correct Complete Address → the columns follow and Complete Address stays.
4. **Data cleanup** (only on go): restore Complete Address to the value entered before the validator ran (from the activity log), then re-geocode the pin:

| Item | Restore Complete Address to |
|---|---|
| EVB 3276450969 | `Zillenhardtstraße 46, 73037, Göppingen, Landkreis Göppingen, Baden-Württemberg, Deutschland` (Lat/Lng are correct; the Location pin's label says Eschenbach) |
| Gebauer 3276440969 | `Obere Dammstraße 8-10, 42653, Solingen, Kreisfreie Stadt Solingen, Nordrhein-Westfalen, Deutschland` |
| Deutsche Post 3276452461 | `Franz-Zebisch-Straße 15, 92637, Weiden in der Oberpfalz, Kreisfreie Stadt Weiden, Bayern, Deutschland` |
| O H A 3276455458 | `Paul-Klinger-Straße 1, 45127, Essen, Kreisfreie Stadt Essen, Nordrhein-Westfalen, Deutschland` |
| Prüfwerk 3288476247 | `Katharinenstraße 30a, 20457, Hamburg, Kreisfreie Stadt Hamburg, Hamburg, Deutschland` |
| Reifen Stiebling 3405081326 | `Jean-Vogel-Straße 10-12, 44625, Herne, Kreisfreie Stadt Herne, Nordrhein-Westfalen, Deutschland` |
| Messink 3405084354 | `Berliner Straße 109-111, 42929, Wermelskirchen, Rheinisch-Bergischer Kreis, Nordrhein-Westfalen, Deutschland` |
| "Marburg", "Troisdorf" rows | IDs not given in the report; find them via the activity log on 09.12 |

   Separately: ~50 of the first 500 rows in the **Vendors** group have English state names inside Complete Address (e.g. Johanniter, CWS, STEINERT). The log can't show whether the validator or the original import put them there (same user), so they are **not** part of this cleanup unless asked.

**Rollback:** redeploy the previous monday-code version (current `HEAD` 9ec07fa) and/or switch the board automations off. No data migration is involved; the code change only alters what gets written.

## 7. Decisions needed before implementing

1. **"User values win" on 5094089644 / 5108088472 / 5099246179** — confirm. The flip side: after a real move, the user must update or clear City/Province/State too, because the validator no longer overwrites them.
2. **Province when empty on the vendor boards**: leave empty (recommended) or fill with HERE's short name?
3. **Mismatch visibility on 5094089644**: the board has no status column, so a city/postcode mismatch shows only in the Developer Center logs. Options: keep as is / add an "Address Check" status column to that board (then map it in `boards.py`).
4. **Step 0** (pause the automations now) — who flips it, Kapil or us?

## 8. Not in scope / risks
- The BC side (one webhook per column) is unchanged. Fewer writes means fewer BC calls, but Kapil's own manual edits still send one call per column.
- HERE check of all 7 rows (09.12): only EVB had a wrong match, fixed by adding the City. For the other six, HERE's answer was correct. Their problems are purely how the app writes that answer (district → Line 2, short county, English state, `30A`), which §3 covers.
- The in-memory loop guard stays; it is no longer what correctness depends on.
