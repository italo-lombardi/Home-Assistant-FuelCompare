# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.8.4] - 2026-12-21

### What's new
- **Servo Saver VIC: Brand** sensor (BP, 7-Eleven, Ampol, …), from Service Victoria's brand list.

### Fixed
- **Malta (EU Oil Bulletin):** Last Updated is back. The EC now writes the bulletin date as text, which was ignored.
- **Servo Saver VIC:** stations open 24 hours now show `00:00-24:00` as today's opening hours instead of `00:00-00:00` (about 300 Victorian stations). The Is Open sensor was already correct.

## [0.8.3] - 2026-12-14

### What's new
- **New: Chile (Copec station feed)** — per-station prices for ~1,900 stations of every brand (Copec, Shell, Aramco, unbranded, …): 93, 95, 97, diesel, kerosene and AdBlue, in pesos per litre. No API key. Find stations with the location search.
- **New: Chile (CNE Bencina en Línea, official)** — the Comisión Nacional de Energía API. Needs a free api.cne.cl account: setup asks for its email and password and checks the login. See [CNE Chile account](https://github.com/italo-lombardi/Home-Assistant-FuelCompare#cne-chile-account).
- **New: Tasmania (FuelCheck TAS)** — official per-station prices for about 290 Tasmanian stations: unleaded, E10, premium 95 and 98, diesel, premium diesel, E85 and LPG, plus opening hours. No API key. A regular poll is one request.
- **UK (Fuel Finder): Phone** sensor with the station's public phone number.
- **Sweden (Bensinpriser.nu): Premium Unleaded (98 E5)** price and **Price Last Updated**, from the report date shown next to each price.
- **Portugal (DGEG): Premium Diesel** (Gasóleo especial).

### Fixed
- **Portugal:** a failed station search during setup is now logged as a warning instead of only showing an empty list.
- **Docs:** FuelCheck NSW covers NSW and some ACT stations, not Tasmania — Tasmanian users should pick FuelCheck TAS. Bensinpriser.nu shows prices for 3 days, not 7.

## [0.8.2] - 2026-12-14

### ⚠️ Upgrade notes
- **carbu.com Luxembourg: entries created before 0.7.0 must be added again.** Their station IDs no longer exist on carbu.com. Delete the old entry and its unavailable entities (including Brand and Last Updated), then run the location search.
- **Saurida (Lithuania): the Premium Diesel sensor is removed.** It never had a value: the column it was meant for is marked farm diesel, not a premium grade. Delete the unavailable entity.

### What's new
- **New: Malaysia (data.gov.my, Ministry of Finance)** — official weekly RON95, RON97 and diesel prices, for Peninsular and East Malaysia.
- **Back: Finland (Statistics Finland), Portugal (DGEG) and carbu.com Luxembourg**, disabled since 0.7.0. Their sources changed and the providers are updated to match. Finland now shows E10, diesel, renewable diesel (as Premium Diesel) and light fuel oil per litre, plus a real Last Updated.
- **Italy (MIMIT): one sensor per extra product** a station sells (e.g. HiQ Perform+, HVO), named as MIMIT publishes it. New products appear on their own; products the station stops selling go unavailable.
- **Italy: Premium Diesel** sensor (Blue Diesel, Hi-Q Diesel, Supreme Diesel, …).
- **Italy: Opening Hours, Working Hours and Is Open**, from the hours the station reports to MIMIT. Many stations don't report them; those sensors stay unknown.

### Fixed
- **Values no longer go unavailable when part of a poll fails**, for every provider (13 providers could blank a fuel price or a field, e.g. when one fuel's request failed). The last value is kept: prices for up to 5 poll intervals, other fields until replaced, also across restarts (even when the source is down at startup). See [Behaviour during fetch failures](https://github.com/italo-lombardi/Home-Assistant-FuelCompare#behaviour-during-fetch-failures).
- **Italy: prices are live.** They now come from MIMIT's per-station data instead of the daily file, which lagged up to ~32 hours.
- **Italy: much less data per poll.** The two MIMIT files (~7.5 MB) are downloaded once a day and shared by all Italian stations, instead of by every station on every poll. Live prices keep updating when those files are down.
- **Italy: Premium Unleaded** now fills (Blue Super, HiQ Perform+, Shell V-Power, …); it was always unavailable.
- **Italy: Amenities** now shows the station's services; it was always unavailable.
- **Italy: Price Last Updated** was 1 hour late in winter and 2 hours in summer.
- **Price Change** now keeps the last real move until the price moves again; it used to reset to "unchanged" on the next poll.
- **Price changed event:** if Home Assistant restarts while a source is down, the first good poll compares against the last known price, so a real move during the outage now fires the event.
- **EC Weekly Oil Bulletin** checks for a new bulletin every 6 hours; it could be up to 7 days late.
- **Czech Republic: price caps update again.** They now come straight from the Ministry of Finance page; the mirror used before stopped updating in July 2026. If the page stops updating, the provider reports an error instead of showing old caps.
- **Croatia: the station picker** no longer matches counties by partial name.
- **Mexico:** reading the national station list no longer briefly freezes Home Assistant.
- **Malta and Moldova: Last Updated** now shows the source's publication date; it was always unknown.
- **Portugal:** a station with no prices now shows as a failed update instead of silent empty sensors.
- **carbu.com (Belgium, Luxembourg):** accented names and addresses show correctly (e.g. "Rue de Trèves", not "Rue de Tr ves").
- **Malta:** reading the EC bulletin no longer briefly freezes Home Assistant.

## [0.8.1] - 2026-12-11

> 🙏 **Thank you, @BassTeQ and @maklyster!** Servo Saver VIC (Victoria) exists because of you: you volunteered to test without the project having its own API key, sent logs and screenshots for every beta, and caught the issues fixed in this release. Huge thanks!

> 🧪 **Testers wanted: providers that need an API key.** Six providers ship **disabled** because the project has no key or subscriber token to test them: **Fuel Prices QLD**, **SAFPIS (South Australia)**, **Tankerkoenig (Germany)**, **Drivstoffpriser (Norway)**, **Opinet (South Korea)** and **mBenzin.cz (Czech Republic)**. QLD and SA also get the new Premium Unleaded 98 sensor, which needs a live check. They are hidden in setup until they're tested. If you have a key and are happy to test, [open a discussion](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/discussions) or [an issue](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/issues): I'll enable the provider in a beta release for you to try. That's exactly how Servo Saver VIC got to ✅ Tested.

> 💡 **Know a fuel price source that isn't supported yet?** [Open a discussion](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/discussions) or [an issue](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/issues) with a link to it, and I'll evaluate adding it.

### ⚠️ Upgrade notes
- **FuelWatch (WA): the "E10" sensor is removed.** It always showed the 98 RON price; that price is now in Premium Unleaded 98. Delete the unavailable E10 entities.
- **Australia: Premium Unleaded is now 95 RON only.** At stations that sell only 98 RON, the price moves to Premium Unleaded 98 and Premium Unleaded becomes unavailable.

### What's new
- **Servo Saver VIC (Victoria)**: ~1 800 stations, with opening hours and Is Open. Needs a free API Consumer ID ([how to get it](https://github.com/italo-lombardi/Home-Assistant-FuelCompare#servo-saver-vic-api-key)); approval takes up to 14 days.
- **Premium Unleaded 98** for all Australian providers, separate from 95. European providers are unchanged (their one premium grade is already 98).
- **FuelWatch (WA): new Opening Hours sensor**, parsed from the station's real hours. Is Open shows unavailable when a station lists no hours.

### Fixed
- **Is Open and Working Hours** follow each station's own hours and time zone, update every minute, and show today's hours. Fuel Finder (UK) Is Open now follows the station's hours (it was always on).
- **Price Change** no longer shows a fake move after a restart, and keeps its last real move.
- **Card:** Opening hours, station page, amenities and Italian Servito prices now show; tiny moves no longer show "▲ +0.00".
- "Opening Hours (OSM)" is renamed to "Opening Hours", with clearer icons for CNG and Has Price.
- **Translations:** Premium Unleaded, Premium Unleaded 98, Premium Diesel, LPG and CNG (e.g. GPL, Autogas, Metano) and a few setup labels were still in English in many languages; they are now translated.
- **Card:** labels and text now follow the Home Assistant language (they were always English).

## [0.8.0] - 2026-12-07

**First stable release since 0.7.4.** Nine new providers (Mexico, Romania, Andorra, Luxembourg, a Netherlands per-station source, Belgian heating oil, and three that need an API key), a dashboard card, price-change triggers, and fixes for wrong or missing data in 8 existing providers (6 found by a station-by-station audit against each upstream). **26 providers are now ✅ Tested.**

### ⚠️ Upgrade notes
- **Requires Home Assistant 2025.11 or newer** (was 2024.1) — needed for the new automation trigger.
- **Iceland (`is_fuel`): the "Premium Unleaded" / "Premium Diesel" sensors are removed** — they were loyalty-card discounts of the same fuel, not premium grades. They now show as unavailable; delete them under **Settings → Devices & services → Entities** (filter "Fuel Compare").
- **pumps.ie (`ie_pumps`) is disabled** — the domain stopped resolving. Existing entries show a setup repair: add a FuelFinder.ie entry, then delete the pumps.ie one.
- **fuelcompare.ie (`ie_fuelcompare`) is removed** — the site shut down on 30 June 2026; affected entries keep showing a repair. Delete them and add a FuelFinder.ie entry.
- **carbu.com Luxembourg (`lu_carbu`) users** — that source has been broken since 0.7.0; switch to petrol.lu (`lu_petrol`, see Known issues) or EU Oil Bulletin Luxembourg.
- **EU Oil Bulletin "EU27" entries now show Euro Area prices** — the bulletin no longer publishes an EU-wide row; this entry previously failed with "not found".
- **Two entries for the same station ID** (e.g. a national source plus EU Oil Bulletin for the same country) used to make one entry's sensors disappear silently. If that happened to you, delete and re-add the affected entry. Its sensors get new entity IDs, so update automations and dashboards that used them; old history is not carried over. Unaffected entries don't change.

> 🧪 **Testers wanted — providers that need an API key.** Seven providers ship **disabled** because they need an API key or subscriber token the project doesn't have: **Fuel Prices QLD**, **Tankerkoenig (Germany)**, **Drivstoffpriser (Norway)**, **SAFPIS (South Australia)**, **Opinet (South Korea)**, **mBenzin.cz (Czech Republic)** and **Servo Saver VIC**. If you hold a key, please enable the provider and [open an issue](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/issues) with your results.

### Known issues
- **Luxembourg (`lu_petrol`)** — petrol.lu is currently down (its site returns an error page); setup aborts until it recovers. EU Oil Bulletin Luxembourg works meanwhile.
- **Montenegro (`me_fuel`)** — data.gov.me is unreachable from some networks; entries retry until it answers.
- **Czech Republic (`cz_ccs`)** — its only source has not updated since July 2026; check the `lastupdated` attribute before relying on the price.

### Added
- **New provider: CRE (Mexico)** — `mx_cre`, keyless official open data, ~13 000 stations with coordinates (regular/premium/diesel).
- **New provider: Monitorul Prețurilor (Romania)** — `ro_monitorulpreturilor`, keyless official Competition Council data; per-station prices via a locality-name search.
- **New provider: Govern d'Andorra (Andorra)** — `ad_govern`, keyless official feed; ~55 stations by parish.
- **New provider: petrol.lu (Luxembourg)** — `lu_petrol`, official statutory maximum prices, replacing the broken carbu.com source (see Known issues).
- **New provider: PompWijzer (Netherlands)** — `nl_pompwijzer`, keyless per-station prices (upgrades NL from the national average).
- **New provider: Belgium heating-oil maximum price** — `be_mazout`, the official SPF Économie daily maximum (mazout) as `kerosene`.
- **New providers that need an API key (ship disabled):** Opinet (`kr_opinet`, South Korea), mBenzin.cz (`cz_mbenzin`, Czech per-station, key free on request) and SAFPIS (`au_sa`, South Australia).
- **Dashboard card (`custom:fuelcompare-card`)** — per-station price board with movement arrows, stale badge, collapsible details and a price-history sparkline. Registers itself on UI-managed dashboards; for YAML dashboards add `/fuelcompare_ie/fuelcompare-card.js` as a `module` resource.
- **Price movement** — each price sensor gains `price_previous`, `price_change`, `price_direction` and `price_is_stale`, kept across restarts.
- **Automation trigger `fuelcompare_ie.price_changed`** — UI-discoverable and optionally station-scoped; also fired as the `fuelcompare_ie_price_changed` event.
- **Italian attended-pump (servito) prices** — `it_mase` adds `unleaded_servito` / `diesel_servito` alongside the cheapest self-service price, plus phone, website and amenities.
- **Diagnostics download** — config-entry and device diagnostics, with API key and coordinates redacted.
- **Repairs** — a nudge after repeated failed updates, and a `setup_failed` repair for entries that never load.

### Fixed
- **Wrong or missing data found by a station-by-station audit against each upstream:**
  - **Belgium (`be_carbu`)** — Super 98 was always empty, and the station address was always empty.
  - **Croatia (`hr_mzoe`)** — ~30 stations showed prices still in the old kuna scale (e.g. €10.49/L); they now show no price. County was always empty and the county picker listed every station; now resolved.
  - **Iceland (`is_fuel`)** — loyalty-card discounts were shown as premium grades (see Upgrade notes).
  - **Netherlands (`nl_anwb`)** — "last updated" read "in EUR"; now the bulletin date.
  - **Slovenia (`si_goriva`)** — some stations showed €0.001/L; the premium sensor was always empty and now reports Eurosuper 100 (Slovenian stations don't sell 98).
  - **EU Oil Bulletin** — the default "EU27" station failed with "not found" (see Upgrade notes).
- **Sweden (`se_bensinpriser`)** — returned no stations, then priceless stations after bensinpriser.nu changed its site; prices now come from each station's page, a blocked page no longer silently blanks prices, and the station picker lists the nearest stations first.
- **FuelFinder.ie (`ie_fuelfinder`)** — returned HTTP 403 after the site added a bot gate.
- **Translations** — the new strings (repairs, trigger, servito sensors) are translated into all 40 non-English locales by native-speaker review.

### Internal
- Live smoke tests now fetch a station and assert a real price for every active provider; disabled providers' tests skip until re-enabled.

## [0.7.4] - 2026-11-14

### Fixed
- **Native-speaker corrections to the Chinese, Japanese, and Korean locales.**
  Strings per native-speaker agent validation 2026-11-14:
  - **zh-Hant / zh-Hans:** `is_open` was "已開放/已开放" ("made accessible") →
    "營業中/营业中" ("open for business"); zh-Hant provider terms de-Mainlandised
    ("提供商"→"供應商"/"資料來源清單", "便民設施"→"便利設施", "列表"→"清單",
    "增大"→"擴大"); zh-Hans standardised on 加油站 (站点/站名 → 加油站/加油站名称)
    and added Latin spacing ("站点ID"→"加油站 ID", "页面URL"→"页面 URL").
  - **ja:** pump-convention fuel names — unleaded 無鉛→レギュラー, premium
    unleaded プレミアム無鉛→ハイオク, premium diesel →ハイグレード軽油;
    opening-hours label aligned to 営業時間（OSM）.
  - **ko:** fuel names 무연→무연휘발유, 프리미엄 무연→고급휘발유, 프리미엄
    경유→고급경유; Irish administrative unit 지역→카운티 (with object/subject
    particle agreement 을→를 / 이→가 for the vowel-final loanword);
    `last_successful_fetch` tightened.
  - **tr:** reviewed, no changes needed (pump terms already correct).
- **"Price last updated" sensor no longer stuck `unknown` for EC Weekly Oil
  Bulletin entries.** The EU bulletin provider stores the free-text header
  string (e.g. `"Oil Bulletin 2026-06-08"`) as the price timestamp, but the
  sensor only parsed strict ISO formats, so every EU/IE/IT entry showed the
  `price_last_updated` sensor and attribute as `unknown` indefinitely. The
  parser now falls back to extracting an embedded `YYYY-MM-DD` or `DD/MM/YYYY`
  date from the header after the ISO attempts fail. Fuel-price values are
  unchanged; only the timestamp now populates.
- **Russian `premium_diesel` / `premium_unleaded` fuel names translated.**
  They were left in English after the locale was added; now `Премиум-дизель`
  and `Премиум неэтилированный` (qualifier-first per native-speaker review).

### Internal
- **Repaired three stale live smoke tests** (`ba_fuel`, `me_fuel`,
  `lt_saurida`) whose constructor calls still passed `latitude`/`longitude`/
  `radius_km` kwargs the providers no longer accept, raising `TypeError`
  before any network call. Coordinates are supplied to `async_list_stations`,
  not the constructor; the stale kwargs are dropped. No shipped-code change.

## [0.7.3] - 2026-07-22

### Added
- **`gb_fuelfinder` — Opening Hours sensor for UK stations.** The Fuel Finder
  CSV now includes per-day opening time columns
  (`forecourts.opening_times.usual_days.*`). The provider parses these into an
  OSM `opening_hours` string (e.g. `Mo-Fr 07:00-22:00; Sa-Su 08:00-20:00`),
  enabling the Is Open binary sensor and the Opening Hours (OSM) sensor for
  all UK stations. Stations with the `twenty_four_hour_fuel` amenity flag set
  report `24/7`. `opening_hours` added to `CAPABILITIES`. Verified live on
  a production Home Assistant install.

### Fixed
- **`binary_sensor.py` — midnight race in `is_on`.** `dt_util.now()` was
  called twice per evaluation: once inside `_get_today_hours_str()` to select
  the weekday key, and again inside `_is_open()` to compare the clock time.
  Calls straddling midnight could use the wrong day's hours. Fixed by
  capturing a single `now = dt_util.now()` snapshot in `is_on` and threading
  it through both calls.
- **`crypto.py` — missing AES block-alignment guard.** `cryptojs_decrypt` did
  not verify that the ciphertext length is a nonzero multiple of 16 before
  passing it to the AES-CBC decryptor. A truncated or corrupt payload now
  raises `ValueError` immediately instead of producing undefined output.
- **`base.py` — `STATION_PAGE_URL` fallback not length-capped.** The 255-char
  HA state-value limit was applied only to template-expanded URLs; the plain
  `STATION_PAGE_URL` homepage fallback was returned unchecked. Both paths now
  enforce the cap.

### Changed
- **`ie_fuelcompare` deprecated — fuelcompare.ie shut down 30 June 2026.** The
  upstream site is no longer reachable, so this provider cannot return data.
  It is now hidden from the config-flow picker (`DISABLED = True`), so new
  entries cannot be created. Existing entries continue to load and now raise
  an ERROR-severity repairs issue instructing the user to delete the entry
  and switch to `ie_fuelfinder` or `ie_pumps`. The provider class remains in
  the registry so orphaned entries stay identifiable rather than crashing on
  startup with "Unknown provider". Scheduled for full removal in a future
  major version.

## [0.7.2] - 2026-06-23

### Fixed
- **FuelWatch (au_fuelwatch) ignored the search radius** — the WA FuelWatch RSS
  endpoint has no native radius parameter, so the provider returned every
  station in the WA Region regardless of the user's `radius_km` setting.
  `async_list_stations` now applies a great-circle (haversine) filter
  client-side when `lat`, `lng` and `radius_km` are supplied, so the station
  picker shows only stations within the configured radius. Reported in #44.
- **e-control (at_econtrol) ignored the search radius** — same class of bug:
  the API hard-caps to 10 nearest stations and exposes no radius parameter,
  so `radius_km` was silently a no-op. `async_list_stations` now applies a
  client-side haversine filter, sharing `haversine_km` from the new
  `providers/_geo` module with au_fuelwatch.
- **Empty station list silently created a broken entry** — for location-search
  providers (e.g. `au_fuelwatch`), choosing coordinates outside the
  provider's coverage area (Sydney + 1 km on a WA-only feed, or a radius
  too small to capture any station) caused the config flow to fall through
  to entry creation with no `station_id`. The runtime then synthesised a
  station_id from lat/lng (e.g. `au_fuelwatch_-33.86880_151.20930`) that no
  provider could resolve, leaving the entry stuck in
  `Failed setup, will retry: Station '…' not found in FuelWatch feed`.
  The config flow now loops back to the previous step (location or
  county) with a `no_stations_found_location` / `no_stations_found`
  error banner so the user can widen the radius or pick a different
  county without restarting the flow from the country picker. The free-text
  station_id fallback that allowed any string through is gone. National-
  average / `global_list` providers (which genuinely have one synthetic
  entry) keep the silent-create shortcut; the EU Oil Bulletin path is
  unchanged.
- **National-average providers asked for coordinates** — Albania, Czech
  Republic, Malta, Moldova, Montenegro, Netherlands and Poland (ORLEN)
  publish only a single national reference row; the config flow
  nonetheless prompted for lat/lng/radius on setup and then discarded
  them. These providers now use `STATION_LOOKUP_MODE = "global_list"`
  (matching EU Oil Bulletin), so the location step is skipped and the
  user goes straight from provider → station picker → entry creation.

### Changed
- Re-enabled six providers verified live against their real upstreams
  during this audit: `al_fuel` (Albania), `cz_ccs` (Czech Republic),
  `md_fuel` (Moldova), `mt_fuel` (Malta), `nl_anwb` (Netherlands) and
  `pl_benzyna` (Poland / ORLEN). README status flipped from ⚠️ Disabled
  to 🤖 Smoke-tested for each. The remaining six providers in the
  "upstream broken" bucket (`ba_fuel`, `dk_fuelfinder`, `es_minetur`,
  `fi_tankille`, `lu_carbu`, `pt_dgeg`) still fail their live probe —
  these stay disabled.

### Internal
- New `providers/_geo.py` module with a shared `haversine_km` function plus
  a `filter_within_radius` helper. Extended with an optional `get_coords`
  callable so providers with nested coord shapes (`at_econtrol`,
  `au_nsw`, `au_qld`, `au_vic`, `ch_tcs`) use the same helper as
  flat-coord providers. All 16 providers that previously carried a
  private `_haversine_km` copy (au_nsw/au_qld/au_vic/be_carbu/ca_qc/
  ch_tcs/es_minetur/fr_carburants/gb_fuelfinder/ie_pumps/is_fuel/it_mase/
  pt_dgeg/se_bensinpriser/si_goriva/no_drivstoff) now import from
  `providers._geo`. Providers whose filter loop matched the helper's
  drop-on-missing-coords contract collapsed their loop into a single
  `filter_within_radius(...)` call (at_econtrol, au_fuelwatch, au_nsw,
  au_qld, au_vic, ch_tcs, ie_pumps, pt_dgeg). The rest (be_carbu, ca_qc,
  es_minetur, fr_carburants, gb_fuelfinder, is_fuel, it_mase,
  no_drivstoff, se_bensinpriser, si_goriva) kept their inline loop —
  each has provider-specific gating (e.g. keep-on-missing-coords,
  late-extracted station IDs) that differs from the helper's strict
  contract — and only swapped the haversine math to `_geo.haversine_km`.
  The duplicate `base.haversine_km` (atan2 formula, numerically
  identical to within ~1e-12 km) is deleted. No behaviour change.
- Dropped unused `latitude`/`longitude`/`radius_km` constructor parameters
  from national-average / no-coords providers (`al_fuel`, `ba_fuel`,
  `dk_fuelfinder`, `eu_oil_bulletin`, `lt_saurida`, `md_fuel`, `me_fuel`,
  `mt_fuel`, `pl_benzyna`) — these providers return a single country-level
  row (or have no per-station GPS at the source) and never read coordinates.
  Also dropped the unused `county` constructor parameter from `ba_fuel`,
  `dk_fuelfinder` and `mt_fuel`, and the `**kwargs` absorber from
  `me_fuel.__init__` so kwarg typos now surface as `TypeError`.
- Aligned the `radius_km=0` contract across **every** client-side filter
  provider: `0` / `None` / missing kwarg = "no filter" (matches
  `providers._geo.filter_within_radius`'s falsy-check semantics).
  Twelve providers used `kwargs.get("radius_km") or self._radius_km`,
  which silently rewrote an explicit `0` back to the constructor default
  (au_nsw, au_qld, au_vic, be_carbu, ca_qc, ch_tcs, de_tankerkoenig,
  es_minetur, fr_carburants, pt_dgeg, se_bensinpriser, si_goriva); three
  more (`at_econtrol`, `au_fuelwatch`, `ie_pumps`) used
  `kwargs.get("radius_km", default)` which preserves `0` but differs
  cosmetically. All fifteen now use the same
  `kwargs["radius_km"] if kwargs.get("radius_km") is not None else <default>`
  ternary that preserves a user-supplied `0`. `ca_qc.__init__` and
  `pt_dgeg.__init__` also dropped their `radius_km or 10.0` init
  rewrites in favour of the strict `is not None` check.
- Added the `no_stations_found` / `no_stations_found_location` /
  `no_stations_found_global` keys to `strings.json` and every locale's
  `config.abort` block (matching the existing `config.error` entries) so
  HA picks up the translated text on the re-rendered location / county
  step and on the `global_list` abort path.

## [0.7.1] - 2026-06-23

### Fixed
- **Multi-station add blocked for location-search providers** — a second (or
  third) station from the same search area could not be added because the
  config flow set the entry unique-ID at the location step (lat/lng-based)
  instead of the station-picker step (station-ID-based). On the second run,
  the lat/lng unique-ID was already taken and `_abort_if_unique_id_configured`
  blocked the flow before the user could pick a different station. Affected
  all providers with `CONFIG_MODE="location"` + `STATION_LOOKUP_MODE=
  "location_search"` (≈ 30 providers including au_fuelwatch, fr_carburants,
  de_tankerkoenig, gb_fuelfinder, es_minetur, it_mase and others). The unique
  ID is now always set from the selected station ID, matching the behaviour of
  `county_search` providers. Fixes #44.
- **Silent entry clobber on empty station list** — when a location-search
  provider returned no stations (API outage, coordinates outside coverage),
  the config flow fell through to `async_create_entry` with the lat/lng
  unique-ID still set, causing HA to silently unload and replace an existing
  entry. The flow now correctly aborts with `already_configured` in this case.

## [0.7.0] - 2026-06-19

First multi-country release. The integration now ships 36 providers across
30 countries (plus an EU-wide regional source) behind a country → provider →
location/station config flow. Existing Ireland entries upgrade in place;
only new-entry creation is filtered for currently-broken upstreams.

### Breaking
- Integration display name renamed from `FuelCompare.ie` → `Fuel Compare`.
  The `fuelcompare_ie` domain is unchanged, so existing entries keep working.
- `ba_fuel`: petrol sensor renamed `unleaded` for cross-provider consistency.
- Entities retain their last-known value on fetch failure instead of going
  `unavailable`. Use `binary_sensor.<name>_data_fetch_problem` and
  `sensor.<name>_last_successful_fetch` to detect outages.

### Added
- 36 providers across 30 countries (plus EU regional source) — see README
  for the full table and status legend (✅ Tested / 🤖 Smoke-tested /
  ⚠️ Disabled).
- Country → provider → location/station config flow. Each entry is
  independent; multiple countries can be tracked simultaneously.
- `binary_sensor.<station>_data_fetch_problem` — `on` when the last poll
  failed.
- `sensor.<station>_last_successful_fetch` — UTC timestamp of the last
  successful poll.
- Provider disable mechanism: new `DISABLED: ClassVar[bool] = False` on
  `BaseProvider`. Setting `True` hides the provider from the config flow
  selectors so users cannot create new entries against a known-broken
  upstream. Existing entries keep loading from cache and fall to
  `unavailable` only when polls fail. Flip back once the upstream is
  fixed.
- Smoke tests: top-level `smoke/` directory (outside `tests/` to avoid the
  `pytest_homeassistant_custom_component` socket block). Skipped unless
  `FUELCOMPARE_RUN_SMOKE=1` is set; one test per provider hits the live
  upstream from a capital-city probe.
- EC Weekly Oil Bulletin (EU) provider: country-list lookup mode for
  providers serving a fixed, spatially uniform list. Picker exposes the 27
  member states + EU27 / Euro-area aggregates.
- New `STATION_LOOKUP_MODE = "global_list"` and `no_stations_found_global`
  error key for global-list providers.
- `CONTRIBUTING.md` for adding new providers.

### Changed
- 12 providers disabled after a live audit returned empty results, HTTP
  4xx, or stale-cache failures: `al_fuel`, `ba_fuel`, `cz_ccs`,
  `dk_fuelfinder`, `es_minetur`, `fi_tankille`, `lu_carbu`, `md_fuel`,
  `mt_fuel`, `nl_anwb`, `pl_benzyna`, `pt_dgeg`. A further 4 providers
  remain disabled pending a tester with credentials (`au_qld`, `au_vic`,
  `de_tankerkoenig`, `no_drivstoff` — all require an API key). README
  marks the 16 disabled providers with the ⚠️ Disabled tier and the 16
  verified providers with the 🤖 Smoke-tested tier.
- Coordinator now surfaces the provider's own error text in `UpdateFailed`
  (e.g. `Provider error: Country code 'XX' not found in EC Oil Bulletin
  data`) instead of the bare class name. Messages over 240 chars are
  truncated. Providers remain responsible for keeping `ProviderError` text
  free of secrets.
- README rewritten to be provider-agnostic — generic entities, config, and
  setup sections; testers-welcome banner; extended disclaimer.
- All 35 translation files updated for the new flow and error keys.

### Fixed
- **EU Oil Bulletin**: `openpyxl>=3.1.0` added to `manifest.json`
  requirements. Without it the lazy import failed silently and
  `async_list_stations` returned `[]`, leaving the config-flow picker
  showing `No stations found for this county. Try a different county.`
  for a country-list provider.
- **EU Oil Bulletin**: config flow no longer asks for coordinates — the EC
  publishes only national weighted averages. Users pick a country
  directly.
- **EU Oil Bulletin**: country picker label shows just the country name;
  the previous label embedded weekly prices and went stale between polls.
- **EU Oil Bulletin**: suggested entry name follows the convention
  `EC Weekly Oil Bulletin (EU) - <Country>`.
- **EU Oil Bulletin**: station-picker description is now generic
  (`Pick a station, region, or country from the list below.`) instead of
  the diesel/petrol wording.
- **pumps.ie**: stations now load — parser rewritten to handle malformed
  API responses. SSL warning shown once on startup, not every poll.
- **ie_fuelfinder**: all stations visible in picker, including those
  without prices yet.
- Config flow: station picker sorted alphabetically; station name
  suggested from the picker label; correct error shown for coordinate vs
  county searches with no results; station page URL capped at 255 chars
  (HA state limit), falls back to provider homepage.

## [0.6.0] - 2026-06-08

### Added
- `binary_sensor.<station>_data_fetch_problem` — `on` when last fetch failed
- `sensor.<station>_last_successful_fetch` — UTC timestamp of last successful fetch

### Changed
- Entities retain last-known value on fetch failure (was `unavailable`)

## [0.5.3] - 2026-06-03

### Fixed
- AES key extraction: layered fallback fixes `Station data not found` after fuelcompare.ie relocated the key

## [0.5.2] - 2026-06-01

### Fixed
- PKCS7 padding validation raises `ValueError` instead of silent corruption
- Config flow fetch exceptions logged at DEBUG

## [0.5.1] - 2026-05-22

### Added
- Two-step config flow with auto-populated station name
- `station_name` sensor; `station_id` in extra state attributes

### Fixed
- `working_hours` / `is_open` use HA timezone

## [0.5.0] - 2026-05-18

### Added
- Encrypted API fallback; dynamic AES key extraction with auto-refresh on rotation

## [0.4.0] - 2026-05-11

### Added
- Full test suite (45 tests, 100% coverage); CI (ruff + pytest); `SECURITY.md`; HA translations

### Fixed
- Duplicate-entry bug; `async_unload_entry` crash; midnight-crossing off-by-one; invalid sensor class

## [0.3.0] - 2026-04-24

### Added
- Translations for 24 languages

## [0.2.0] - 2026-04-24

### Added
- `price_last_updated` sensor; shared HA HTTP session

## [0.1.0] - 2026-04-15

### Added
- Brand, county, working hours, is-open, facilities sensors

## [0.0.1] - 2026-04-15

### Added
- Initial release: unleaded/diesel price sensors, config flow, 30-minute auto-refresh
