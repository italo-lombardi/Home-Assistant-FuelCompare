# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.8.0] - 2026-12-07

> 🧪 **Testers wanted — key-gated providers.** Seven providers ship **disabled** because they need an API key or subscriber token the project doesn't have: **Fuel Prices QLD**, **Tankerkoenig (Germany)**, **Drivstoffpriser (Norway)**, **SAFPIS (South Australia)**, **Opinet (South Korea)**, **mBenzin.cz (Czech Republic)** and **Servo Saver VIC**. If you hold a key, please enable the provider and [open an issue](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/issues) with your results.

### Known issues
- **Luxembourg (`lu_petrol`)** — petrol.lu is currently down (its site returns an error page); setup aborts until it recovers. EU Oil Bulletin Luxembourg works meanwhile.
- **Montenegro (`me_fuel`)** — data.gov.me is unreachable from some networks; entries retry until it answers.
- **Czech Republic (`cz_ccs`)** — its only source has not updated since July 2026; check the `lastupdated` attribute before relying on the price.

### Added
- **New provider: Belgium heating-oil max price** — `be_mazout`, the official SPF Économie daily maximum heating-oil (mazout) price via the keyless in4fuels.be mirror → `kerosene`; a single national pseudo-station.
- **New provider: Govern d'Andorra (Andorra)** — `ad_govern`, keyless official Govern d'Andorra feed; ~55 per-station prices by parish (gasolina 95/98 → unleaded/premium, gasoil → diesel, heating gasoil → kerosene).
- **New provider: CRE (Mexico)** — `mx_cre`, keyless official CRE open-data feeds, ~13 000 per-station prices with coordinates (regular/premium/diesel).
- **New provider: Monitorul Prețurilor (Romania)** — `ro_monitorulpreturilor`, keyless official Competition Council data; per-station prices with coordinates (unleaded/premium/diesel/premium diesel/LPG), via a locality-name search.
- **New provider: Opinet (South Korea)** — `kr_opinet`, national-average prices; ships **disabled** (needs a free Opinet API key).
- **New provider: mBenzin.cz (Czech Republic)** — `cz_mbenzin`, per-station prices complementing `cz_ccs`; ships **disabled** (needs a key, free on request from mBenzin.cz).
- **New provider: PompWijzer (Netherlands)** — `nl_pompwijzer`, keyless per-station prices; upgrades NL from the national-average `nl_anwb` fallback. Enabled by default.
- **New provider: SAFPIS (South Australia)** — `au_sa`; ships **disabled** (needs a SAFPIS subscriber token).
- **New provider: petrol.lu (Luxembourg)** — `lu_petrol`, official statutory max prices as a national pseudo-station, replacing the broken carbu.com source.
- **Richer Italian station data** — `it_mase` now also exposes phone, website, and services/amenities (best-effort).
- **Italian attended-pump (servito) prices** — `it_mase` now also exposes `unleaded_servito` and `diesel_servito`: the staffed-pump price (often ~10–30 c/L dearer than self-service), read from the MIMIT feed's `isSelf=0` rows. The base `unleaded`/`diesel` keep the cheapest (self) price. ~40% of Italian stations report servito for these fuels.
- **Price-movement attributes** — each price sensor gains `price_previous`, `price_change`, `price_direction`, and a `price_is_stale` flag.
- **New `fuelcompare_ie_price_changed` event** — fired when a tracked price changes (payload: station_id, station_name, fuel_type, old_price, new_price).
- **Named automation trigger `fuelcompare_ie.price_changed`** — UI-discoverable, optionally station-scoped; needs HA 2025.11+ (raised the `hacs.json` floor).
- **Dashboard card (`custom:fuelcompare-card`)** — per-station price board with movement arrows, stale badge, clickable tiles, collapsible details + price-history sparkline; auto-registers as a Lovelace resource. A `details_expanded` toggle (default off) opens the More-info section by default.
- **Downloadable diagnostics** — config-entry + device diagnostics with API key and coordinates redacted.
- **Stale-provider repairs nudge** — raised after several consecutive failed updates, pointing to the diagnostics download; clears on the next success.

### Removed
- **Removed the dead `ie_fuelcompare` provider** — fuelcompare.ie offline since 30 June 2026; existing entries load inert with a repair pointing to `ie_fuelfinder`/`ie_pumps`, and an unknown provider key now fails cleanly.

### Changed
- **New repairs/trigger strings translated into all 40 non-English locales** — `provider_stale`, `setup_failed`, and the `price_changed` trigger, native-speaker validated.
- **Servo Saver VIC (`au_vic`) kept disabled** — still off (keyed, untested); retains DEBUG diagnostics for testers (API key never logged).
- **pumps.ie (`ie_pumps`) disabled** — the domain stopped resolving in December 2026; hidden from new setups, existing entries raise a setup repair. Use FuelFinder.ie.

### Fixed
- **Price movement now survives a restart** — the price sensor restores its last recorded value on startup, so the card's movement arrow shows on the first post-restart poll instead of staying blank for ~2 polls.
- **Sweden (`se_bensinpriser`) returned priceless stations** — bensinpriser.nu dropped prices from the map feed; prices now read from each station's detail page.
- **Diagnostics mislabelled metadata as fuels** — `fuels_with_value` now lists only real fuel-price keys.
- **Broken-from-boot entries now surface a repair** — setup failures are counted across retries and raise `setup_failed` once past the threshold.
- **FuelFinder.ie (`ie_fuelfinder`) returned HTTP 403** — Vercel bot gate now rejects non-browser UAs; the provider sends the site's own browser UA.
- **Sweden (`se_bensinpriser`) returned no stations** — now accepts the new `{"stations": […]}` feed shape as well as the bare array.
- **Backfilled 35 translations** with seven fields added to `en.json` after the originals were written (`show_on_map`, `provider_label`, `country_code`, `station_page_url`, `station_id`, `device_tracker.station_tracker`).
- **`fuelcompare_ie_deprecation` description** updated to past tense across all 35 legacy locales.
- **`abort.no_stations_found` / `_location`** now carry the "Cancel and try…" instruction across all 35 legacy locales.
- **Language-specific translation fixes** — register, false-friend, typo, and terminology corrections across de/fr/da/bs/ca/gl/el/es/et/pt/eu/fi/ga/is/lb/lv/nl/nn/ro/ru/sr/tr/uk.
- **Romania (`ro_monitorulpreturilor`) failed TLS verification in Home Assistant** — the site serves the wrong Sectigo intermediate; the provider now pins the missing one (verification stays on).
- **Sweden (`se_bensinpriser`) blanked prices silently on a blocked detail page** — a failed detail request (e.g. Cloudflare 403) now raises, so the last prices are kept and the fetch problem is reported.
- **Sweden (`se_bensinpriser`) station picker now lists nearest stations first** — was alphabetical, which buried nearby stations behind stale ones of the same brand.
- **Two providers sharing a station ID silently lost all sensors** (e.g. Belgium heating oil + EU Oil Bulletin Belgium, both `BE`) — new entries now get provider-scoped entity and device IDs; existing entries keep their IDs unchanged (re-add an affected entry to fix it).
- **Belgium (`be_carbu`) Super 98 was always empty** — carbu.com's slug is `SP98`, not `E5`.
- **Belgium (`be_carbu`) station address was always empty** — the `<br/>` inside the address attribute cut parsing short.
- **Belgium heating oil (`be_mazout`) showed tomorrow's price** — now reports the maximum price currently in force.
- **Iceland (`is_fuel`) showed loyalty-card discounts as "Premium" grades** — the feed has no premium fuel; those sensors are removed (existing Premium sensors for Gasvaktin go unavailable).
- **Slovenia (`si_goriva`) showed €0.001/L at some stations** — the upstream "no price" placeholder now reads as no price.
- **Netherlands (`nl_anwb`) "last updated" read "in EUR"** — now shows the bulletin date.
- **Croatia (`hr_mzoe`) showed stale kuna-scale prices (e.g. €10.49/L) at ~30 stations** — values above €3/L are now treated as no price.
- **Croatia (`hr_mzoe`) county was always empty and the county picker listed every station** — county now resolved from the station's settlement (stations whose county can't be resolved still appear in every county list).
- **EU Oil Bulletin default station failed ("country 'EU27' not found")** — current bulletins publish no EU-wide row; `EU27` (the old default and setup hint) now falls back to the Euro Area aggregate, and the default is `EURO`.
- **Slovenia (`si_goriva`) premium was always empty** — no Slovenian station publishes 98; Eurosuper 100 now fills `premium_unleaded`.

### Internal
- Live smoke tests for disabled providers (`ba_fuel`, `es_minetur`, `lu_carbu`, `fi_tankille`) now skip while disabled instead of failing, and resume if re-enabled.
- Live smoke tests for every active provider now fetch a station and assert a real price, not just a station list.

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
