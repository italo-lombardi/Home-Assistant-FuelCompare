// Unit tests for the Fuel Compare dashboard card.
// Runs the REAL method bodies extracted from the shipped card source (via
// _cardsrc.mjs) so the tests can't drift from what ships. render()/_tile() use
// Lit `html` which isn't available under node, so only the pure data-binding
// and editor logic is exercised here — plus source-level guards on the parts
// that can't run under node (element/editor registration, html-escaping).
//
// Run: node --test 'tests/**/*.mjs'

import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { cardSource, extractMethods, extractFunction } from "./_cardsrc.mjs";

const DOMAIN = "fuelcompare_ie";

// The extracted method bodies reference module-level consts (DOMAIN, FUELS,
// FUEL_KEYS) that aren't in scope under a Function wrapper — inject them on
// globalThis so the real bodies resolve them, same pattern as the reference
// card's test harness.
globalThis.DOMAIN = DOMAIN;
globalThis.FUELS = {
  unleaded: { icon: "mdi:gas-station", label: "Unleaded" },
  diesel: { icon: "mdi:gas-station-outline", label: "Diesel" },
};
globalThis.FUEL_KEYS = Object.keys(globalThis.FUELS);
globalThis.INFO_FIELDS = [
  { suffix: "address", label: "Address", kind: "text" },
  { suffix: "phone", label: "Phone", kind: "tel" },
  { suffix: "website", label: "Website", kind: "url" },
  { suffix: "price_confidence", label: "Price confidence", kind: "text" },
];
// Card-only text table + its two lookup helpers, taken from the shipped source.
globalThis.CARD_STRINGS = JSON.parse(
  cardSource.match(/const CARD_STRINGS = (\{[\s\S]*?\n\});/)[1],
);
globalThis.cardText = extractFunction("cardText");
globalThis.entityLabel = extractFunction("entityLabel");
globalThis.FACILITIES = [
  { suffix: "has_shop", label: "Shop", icon: "mdi:shopping" },
  { suffix: "has_toilet", label: "Toilet", icon: "mdi:toilet" },
];

// hass stub. Price sensors carry a `fuel_type` state attribute (the reliable
// frontend key — unique_id is NOT exposed in the frontend registry).
function makeHass() {
  return {
    entities: {
      "sensor.shell_unleaded": {
        entity_id: "sensor.shell_unleaded",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "sensor.shell_diesel": {
        entity_id: "sensor.shell_diesel",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "sensor.shell_brand": {
        entity_id: "sensor.shell_brand",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "sensor.shell_provider_label": {
        entity_id: "sensor.shell_provider_label",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "binary_sensor.shell_is_open": {
        entity_id: "binary_sensor.shell_is_open",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "sensor.shell_address": {
        entity_id: "sensor.shell_address",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "sensor.shell_phone": {
        entity_id: "sensor.shell_phone",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "sensor.shell_website": {
        entity_id: "sensor.shell_website",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "sensor.shell_price_confidence": {
        entity_id: "sensor.shell_price_confidence",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "binary_sensor.shell_has_shop": {
        entity_id: "binary_sensor.shell_has_shop",
        device_id: "dev1",
        platform: DOMAIN,
      },
      "binary_sensor.shell_has_toilet": {
        entity_id: "binary_sensor.shell_has_toilet",
        device_id: "dev1",
        platform: DOMAIN,
      },
      // our platform, different device → must be ignored for dev1
      "sensor.elsewhere_unleaded": {
        entity_id: "sensor.elsewhere_unleaded",
        device_id: "dev2",
        platform: DOMAIN,
      },
      // same device, different platform → must be ignored
      "sensor.other": {
        entity_id: "sensor.other",
        device_id: "dev1",
        platform: "other_integration",
      },
    },
    states: {
      "sensor.shell_unleaded": {
        state: "1.859",
        attributes: {
          fuel_type: "unleaded",
          unit_of_measurement: "€",
          price_direction: "down",
          price_is_stale: false,
        },
      },
      "sensor.shell_diesel": {
        state: "1.729",
        attributes: { fuel_type: "diesel", unit_of_measurement: "€" },
      },
      "sensor.shell_brand": { state: "Shell", attributes: {} },
      "sensor.shell_provider_label": { state: "FuelFinder.ie", attributes: {} },
      "binary_sensor.shell_is_open": {
        state: "on",
        attributes: {},
      },
      "sensor.shell_address": {
        entity_id: "sensor.shell_address",
        state: "1 King St, Dublin",
        attributes: {},
      },
      "sensor.shell_phone": {
        entity_id: "sensor.shell_phone",
        state: "+353 1 234 5678",
        attributes: {},
      },
      "sensor.shell_website": {
        entity_id: "sensor.shell_website",
        state: "https://shell.ie/station",
        attributes: {},
      },
      // present but empty → must NOT produce a row
      "sensor.shell_price_confidence": {
        entity_id: "sensor.shell_price_confidence",
        state: "unknown",
        attributes: {},
      },
      "binary_sensor.shell_has_shop": { state: "on", attributes: {} },
      "binary_sensor.shell_has_toilet": { state: "off", attributes: {} },
    },
    devices: {
      dev1: { name: "Shell Main St", name_by_user: null },
    },
  };
}

// ── source-level guards (can't run render()/define under node) ───────────────

test("card + editor elements and customCards entry are registered in source", () => {
  assert.ok(
    cardSource.includes('customElements.define("fuelcompare-card", FuelCompareCard)'),
    "card element not registered",
  );
  assert.ok(
    cardSource.includes(
      'customElements.define("fuelcompare-card-editor", FuelCompareCardEditor)',
    ),
    "editor element not registered",
  );
  assert.ok(
    cardSource.includes('type: "fuelcompare-card"'),
    "card not in window.customCards",
  );
});

test("no unsafe HTML sink in the card source (XSS guard)", () => {
  for (const sink of [
    "innerHTML",
    "unsafeHTML",
    "document.write",
    "insertAdjacentHTML",
    "outerHTML",
    "eval(",
  ]) {
    assert.ok(
      !cardSource.includes(sink),
      `card source must not use ${sink} (XSS risk) — render via Lit html\`\` only`,
    );
  }
});

test("editor device selector is filtered to this integration", () => {
  assert.ok(
    cardSource.includes("selector: { device: { integration: DOMAIN } }"),
    "device selector not filtered to the integration",
  );
});

test("price binding keys off the fuel_type attribute, NOT unique_id", () => {
  // Regression guard for the "No fuel prices available yet" bug: the frontend
  // entity registry does not carry unique_id, so the card must bind by the
  // fuel_type state attribute.
  assert.ok(
    cardSource.includes("st.attributes.fuel_type === fuelKey"),
    "price state must be matched by the fuel_type attribute",
  );
  // No code path may read `.unique_id` off a registry entry (comments that
  // mention the word are fine — hence the property-access check, not a bare
  // word search).
  assert.ok(
    !/\.unique_id\b/.test(cardSource),
    "card must not read .unique_id (absent in the frontend registry)",
  );
});

// ── _deviceEntities / _deviceStates / _priceState (binding — the core) ───────

test("_deviceEntities returns only this device's entities on our platform", () => {
  const Stub = extractMethods(["_deviceEntities"]);
  const c = new Stub({ hass: makeHass() });
  c._config = { device: "dev1" };
  const ids = c._deviceEntities().map((e) => e.entity_id);
  assert.ok(ids.includes("sensor.shell_unleaded"));
  assert.ok(!ids.includes("sensor.other")); // other platform
  assert.ok(!ids.includes("sensor.elsewhere_unleaded")); // other device
});

test("_deviceEntities is empty with no device or no hass", () => {
  const Stub = extractMethods(["_deviceEntities"]);
  const c = new Stub({ hass: makeHass() });
  c._config = {};
  assert.deepEqual(c._deviceEntities(), []);
  const c2 = new Stub({ hass: null });
  c2._config = { device: "dev1" };
  assert.deepEqual(c2._deviceEntities(), []);
});

test("_priceState finds the price by fuel_type attribute", () => {
  const Stub = extractMethods(["_deviceEntities", "_deviceStates", "_priceState"]);
  const c = new Stub({ hass: makeHass() });
  c._config = { device: "dev1" };
  assert.equal(c._priceState("unleaded").state, "1.859");
  assert.equal(c._priceState("diesel").state, "1.729");
  assert.equal(c._priceState("lpg"), undefined); // not sold here
});

test("_byIdSuffix resolves info sensors by entity_id tail + domain prefix", () => {
  const Stub = extractMethods(["_deviceEntities", "_byIdSuffix"]);
  const c = new Stub({ hass: makeHass() });
  c._config = { device: "dev1" };
  assert.equal(c._byIdSuffix("brand", "sensor.").state, "Shell");
  // Real backend tail is `provider_label` (ProviderLabelSensor
  // translation_key), NOT `data_provider` — guards the mismatch bug.
  assert.equal(c._byIdSuffix("provider_label", "sensor.").state, "FuelFinder.ie");
  assert.equal(c._byIdSuffix("data_provider", "sensor."), undefined);
});

test("_openState finds the open binary_sensor by entity_id tail (no device_class)", () => {
  // The shipped StationIsOpenBinarySensor sets NO device_class, so the match
  // must work on the entity_id `_is_open` tail alone.
  const Stub = extractMethods(["_deviceEntities", "_byIdSuffix", "_openState"]);
  const c = new Stub({ hass: makeHass() });
  c._config = { device: "dev1" };
  assert.equal(c._openState().state, "on");
});

// ── _deviceName ──────────────────────────────────────────────────────────────

test("_deviceName prefers config title, then name_by_user, then device name", () => {
  const Stub = extractMethods(["_deviceName"]);
  const hass = makeHass();

  const c = new Stub({ hass });
  c._config = { device: "dev1", title: "My Pump" };
  assert.equal(c._deviceName(), "My Pump");

  const c2 = new Stub({ hass });
  c2._config = { device: "dev1" };
  assert.equal(c2._deviceName(), "Shell Main St");

  hass.devices.dev1.name_by_user = "Renamed";
  const c3 = new Stub({ hass });
  c3._config = { device: "dev1" };
  assert.equal(c3._deviceName(), "Renamed");
});

test("_deviceName falls back to a constant when the device is unknown", () => {
  const Stub = extractMethods(["_deviceName"]);
  const c = new Stub({ hass: makeHass() });
  c._config = { device: "missing" };
  assert.equal(c._deviceName(), "Fuel Compare");
});

// ── editor: _label / _valueChanged ───────────────────────────────────────────

test("editor _label maps known schema names, passes through unknown", () => {
  const Stub = extractMethods(["_label"]);
  const c = new Stub({});
  assert.equal(c._label({ name: "device" }), "Station");
  assert.equal(c._label({ name: "show_movement" }), "Show price movement");
  assert.equal(c._label({ name: "whatever" }), "whatever");
});

test("editor _valueChanged emits a config-changed event with the card type", () => {
  const Stub = extractMethods(["_valueChanged"]);
  const c = new Stub({});
  let captured = null;
  c.dispatchEvent = (ev) => {
    captured = ev;
  };
  globalThis.CustomEvent = class {
    constructor(type, init) {
      this.type = type;
      this.detail = init?.detail;
      this.bubbles = init?.bubbles;
      this.composed = init?.composed;
    }
  };
  c._valueChanged({ detail: { value: { device: "dev1", title: "X" } } });
  assert.equal(captured.type, "config-changed");
  assert.equal(captured.detail.config.type, "custom:fuelcompare-card");
  assert.equal(captured.detail.config.device, "dev1");
  assert.equal(captured.detail.config.title, "X");
});

// ── clickable tiles: _moreInfo ───────────────────────────────────────────────

test("_moreInfo fires hass-more-info for the entity (bubbles + composed)", () => {
  const Stub = extractMethods(["_moreInfo"]);
  const c = new Stub({});
  let captured = null;
  c.dispatchEvent = (ev) => {
    captured = ev;
  };
  globalThis.CustomEvent = class {
    constructor(type, init) {
      this.type = type;
      this.detail = init?.detail;
      this.bubbles = init?.bubbles;
      this.composed = init?.composed;
    }
  };
  c._moreInfo("sensor.shell_unleaded");
  assert.equal(captured.type, "hass-more-info");
  assert.equal(captured.detail.entityId, "sensor.shell_unleaded");
  assert.equal(captured.bubbles, true);
  assert.equal(captured.composed, true);
});

test("_moreInfo ignores an empty/invalid entity id", () => {
  const Stub = extractMethods(["_moreInfo"]);
  const c = new Stub({});
  let fired = false;
  c.dispatchEvent = () => {
    fired = true;
  };
  c._moreInfo("");
  c._moreInfo(null);
  assert.equal(fired, false);
});

test("price tiles carry the entity_id (so clicks open the right entity)", () => {
  // The render loop pushes entity_id from the matched price state; guard the
  // source so a refactor can't drop it (a tile with no entity_id = dead click).
  assert.ok(
    cardSource.includes("entity_id: st.entity_id"),
    "price tile must carry entity_id for the click handler",
  );
  assert.ok(
    cardSource.includes("@click=${() => this._moreInfo(t.entity_id)}"),
    "tile must wire @click to _moreInfo",
  );
});

// ── more-info section: _safeUrl / _infoRows / _facilityChips / toggle ────────

test("_safeUrl allows only http(s), rejects javascript:/data:/other (XSS guard)", () => {
  const Stub = extractMethods(["_safeUrl"]);
  const c = new Stub({});
  assert.equal(c._safeUrl("https://x.ie"), "https://x.ie");
  assert.equal(c._safeUrl("http://x.ie"), "http://x.ie");
  assert.equal(c._safeUrl("  https://x.ie  "), "https://x.ie");
  assert.equal(c._safeUrl("javascript:alert(1)"), null);
  assert.equal(c._safeUrl("data:text/html,x"), null);
  assert.equal(c._safeUrl("ftp://x"), null);
  assert.equal(c._safeUrl("/relative"), null);
  assert.equal(c._safeUrl(123), null);
  assert.equal(c._safeUrl(null), null);
});

test("_infoRows returns only present, non-empty info fields (real entity ids)", () => {
  const Stub = extractMethods([
    "_deviceEntities",
    "_byIdSuffix",
    "_hasValue",
    "_infoRows",
  ]);
  const c = new Stub({ hass: makeHass() });
  c._config = { device: "dev1" };
  const rows = c._infoRows();
  const byLabel = Object.fromEntries(rows.map((r) => [r.label, r]));
  assert.ok(byLabel.Address && byLabel.Address.value === "1 King St, Dublin");
  assert.ok(byLabel.Phone && byLabel.Phone.kind === "tel");
  assert.ok(byLabel.Website && byLabel.Website.kind === "url");
  // price_confidence is "unknown" → gated out, no blank row
  assert.ok(!("Price confidence" in byLabel));
  assert.ok(rows.every((r) => typeof r.entity_id === "string" && r.entity_id));
});

test("_facilityChips returns only facilities that are present AND on", () => {
  const Stub = extractMethods(["_deviceEntities", "_byIdSuffix", "_facilityChips"]);
  const c = new Stub({ hass: makeHass() });
  c._config = { device: "dev1" };
  const chips = c._facilityChips().map((ch) => ch.label);
  assert.deepEqual(chips, ["Shop"]); // has_shop on; has_toilet off → excluded
});

test("_toggleExpanded flips the expanded flag", () => {
  const Stub = extractMethods(["_toggleExpanded"]);
  const c = new Stub({});
  c._expanded = false;
  c._toggleExpanded();
  assert.equal(c._expanded, true);
  c._toggleExpanded();
  assert.equal(c._expanded, false);
});

test("setConfig: details_expanded defaults off (collapsed)", () => {
  const Stub = extractMethods(["setConfig"]);
  const c = new Stub({});
  c.setConfig({ device: "dev1" });
  assert.equal(c._config.details_expanded, false);
  assert.equal(c._expanded, false, "More-info starts collapsed by default");
});

test("setConfig: details_expanded on seeds expanded state", () => {
  const Stub = extractMethods(["setConfig"]);
  const c = new Stub({});
  c.setConfig({ device: "dev1", details_expanded: true });
  assert.equal(c._config.details_expanded, true);
  assert.equal(c._expanded, true, "More-info starts expanded when configured");
});

test("website link is gated through _safeUrl in source (no raw href)", () => {
  assert.ok(
    cardSource.includes("const url = this._safeUrl(r.value)"),
    "url value must pass through _safeUrl before becoming a link",
  );
  assert.ok(
    !/href=\$\{r\.value\}/.test(cardSource),
    "must not bind an anchor href directly to the raw provider value",
  );
});

test("more-info toggle reflects _expanded (default collapsed)", () => {
  assert.ok(
    cardSource.includes('aria-expanded=${this._expanded ? "true" : "false"}'),
    "toggle must reflect _expanded via aria-expanded",
  );
});

// ── timestamp rows: relative time + both source & fetch ──────────────────────

test("timestamp info kind renders via ha-relative-time with an absolute title", () => {
  assert.ok(
    cardSource.includes('r.kind === "timestamp"'),
    "a timestamp render branch must exist",
  );
  assert.ok(
    cardSource.includes("<ha-relative-time"),
    "timestamp must render as ha-relative-time (live relative)",
  );
  assert.ok(
    /title=\$\{d\.toLocaleString\(\)\}/.test(cardSource),
    "timestamp must carry the absolute time as a hover title",
  );
  // invalid datetime falls back to plain text, not a broken element
  assert.ok(
    cardSource.includes("if (Number.isNaN(d.getTime())) return html`${r.value}`"),
    "invalid timestamp must fall back to plain text",
  );
});

test("more-info exposes BOTH the source price time and HA's last-fetched time", () => {
  assert.ok(
    cardSource.includes('suffix: "price_last_updated"') &&
      cardSource.includes("Price updated (source)"),
    "source price time row (relabelled) must be present",
  );
  assert.ok(
    cardSource.includes('suffix: "last_successful_fetch"') &&
      cardSource.includes('label: "Last fetched"'),
    "HA last-fetched row must be present",
  );
});

// ── editor: every toggle always offered, with a provider note ──────────────

test("editor _schema always offers every toggle, whatever the station has", () => {
  // Inject the shipped EDITOR_TOGGLES (module const) so the real body resolves it.
  globalThis.EDITOR_TOGGLES = JSON.parse(
    cardSource.match(/const EDITOR_TOGGLES = (\[[^\]]*\]);/)[1],
  );
  const Stub = extractMethods(["_schema"]);
  for (const hass of [makeHass(), { entities: {}, states: {} }]) {
    const c = new Stub({ hass });
    c._config = { device: "dev1" };
    const names = c._schema().flatMap((s) => (s.schema ? s.schema.map((x) => x.name) : [s.name]));
    for (const t of ["device", "title", "show_movement", "show_history", "show_status", "details_expanded"]) {
      assert.ok(names.includes(t), `${t} must always be offered`);
    }
  }
});

test("editor renders a note that some options depend on the provider", () => {
  assert.match(cardSource, /<ha-alert alert-type="info">\$\{cardText\(this\.hass, "ed_note"\)\}<\/ha-alert>/);
  assert.match(CARD_STRINGS.en.ed_note, /may have no effect for every provider/);
});

// ── card text i18n ───────────────────────────────────────────────────────────

test("card text exists for every integration language with the same keys", () => {
  const dir = new URL("../../custom_components/fuelcompare_ie/translations/", import.meta.url);
  const langs = readdirSync(dir).map((f) => f.replace(/\.json$/, "")).sort();
  assert.deepEqual(Object.keys(CARD_STRINGS).sort(), langs);
  const keys = Object.keys(CARD_STRINGS.en).sort();
  for (const [lang, t] of Object.entries(CARD_STRINGS)) {
    assert.deepEqual(Object.keys(t).sort(), keys, `${lang} keys`);
    for (const [k, v] of Object.entries(t)) assert.ok(v, `${lang}.${k} empty`);
    assert.ok(t.history_head.includes("{days}"), `${lang} history_head keeps {days}`);
  }
});

test("cardText picks the HA language, then its base language, then English", () => {
  assert.equal(cardText({ locale: { language: "de" } }, "open"), CARD_STRINGS.de.open);
  assert.equal(cardText({ language: "zh-Hant" }, "open"), CARD_STRINGS["zh-Hant"].open);
  assert.equal(cardText({ locale: { language: "pt-BR" } }, "closed"), CARD_STRINGS.pt.closed);
  assert.equal(cardText({ language: "xx" }, "open"), "Open");
  assert.equal(cardText(undefined, "invalid_config"), "Invalid configuration");
});

test("entityLabel uses the integration's translated entity name, else the fallback", () => {
  const hass = {
    localize: (k) => (k === "component.fuelcompare_ie.entity.sensor.diesel.name" ? "Dízel" : ""),
  };
  assert.equal(entityLabel(hass, "sensor", "diesel", "Diesel"), "Dízel");
  assert.equal(entityLabel(hass, "sensor", "lpg", "LPG"), "LPG");
  assert.equal(entityLabel(undefined, "sensor", "lpg", "LPG"), "LPG");
});

test("card requests the integration's entity translations once", () => {
  const Stub = extractMethods(["updated"]);
  const calls = [];
  const c = new Stub({ hass: { loadBackendTranslation: (...a) => (calls.push(a), Promise.reject(new Error("x"))) } });
  c._config = { show_history: false };
  c.updated();
  c.updated();
  assert.deepEqual(calls, [["entity", "fuelcompare_ie"]]);
});

test("editor labels follow the HA language", () => {
  const Stub = extractMethods(["_label"]);
  const c = new Stub({ hass: { locale: { language: "fr" } } });
  assert.equal(c._label({ name: "show_history" }), CARD_STRINGS.fr.ed_show_history);
});

// ── price history sparkline ──────────────────────────────────────────────────

test("sparklinePoints scales a series into a viewBox, inverts y (higher=up)", () => {
  const fn = extractFunction("sparklinePoints");
  // ascending series 1,2,3 across width 120 height 24, pad 1
  const pts = fn([1, 2, 3], 120, 24).split(" ").map((p) => p.split(",").map(Number));
  assert.equal(pts.length, 3);
  // x spans pad..(w-pad)
  assert.equal(pts[0][0], 1);
  assert.equal(pts[2][0], 119);
  // higher value → smaller y (top). min(1) is at bottom, max(3) at top.
  assert.ok(pts[0][1] > pts[2][1], "ascending prices must trend upward (smaller y)");
});

test("sparklinePoints returns '' for <2 finite points", () => {
  const fn = extractFunction("sparklinePoints");
  assert.equal(fn([], 120, 24), "");
  assert.equal(fn([5], 120, 24), "");
  assert.equal(fn([NaN, Infinity], 120, 24), "");
});

test("sparklinePoints handles a flat series without NaN/divide-by-zero", () => {
  const fn = extractFunction("sparklinePoints");
  const pts = fn([2, 2, 2], 120, 24);
  assert.ok(pts.length > 0);
  assert.ok(!/NaN/.test(pts), "flat series must not produce NaN coordinates");
});

test("history fetch uses recorder statistics + guards against refetch/errors", () => {
  // Source guards for the async ws path (can't run callWS under node).
  assert.ok(
    cardSource.includes('type: "recorder/statistics_during_period"'),
    "history must come from recorder statistics",
  );
  assert.ok(
    cardSource.includes("key === this._historyKey"),
    "must skip refetch when the entity key is unchanged (no per-tick refetch)",
  );
  assert.ok(
    /catch \(err\)[\s\S]*this\._history = \{\}/.test(cardSource),
    "a failed statistics call must degrade to empty history, not crash",
  );
  assert.ok(
    cardSource.includes("No history yet"),
    "empty history must show a friendly message",
  );
});

// ── price-change formatting ──────────────────────────────────────────────────

test("formatDelta hides moves below display precision (no '-0.00')", () => {
  const fn = extractFunction("formatDelta");
  assert.equal(fn(-0.0004), "");
  assert.equal(fn(0.0004), "");
  assert.equal(fn(0), "");
  assert.equal(fn(undefined), "");
  assert.equal(fn(NaN), "");
  assert.equal(fn(Infinity), "");
  // half-step is symmetric: both directions round away from zero and show
  assert.match(fn(0.0005), /^\+0[.,]001$/);
  assert.match(fn(-0.0005), /^-0[.,]001$/);
  assert.match(fn(-0.001), /^-0[.,]001$/);
  assert.match(fn(0.012), /^\+0[.,]012$/);
});

test("_tile treats a sub-precision move as unchanged, not up/down", () => {
  assert.match(
    cardSource,
    /if \(!delta && \(dir === "up" \|\| dir === "down"\)\) dir = "unchanged";/,
  );
});

test("card FUELS mirrors sensor.py _PRICE_SENSOR_REGISTRY (keys + icons)", async () => {
  const { readFileSync } = await import("node:fs");
  const py = readFileSync(
    new URL("../../custom_components/fuelcompare_ie/sensor.py", import.meta.url),
    "utf8",
  );
  const block = py.match(/_PRICE_SENSOR_REGISTRY[^{]*\{([\s\S]*?)\n\}/)[1];
  const registry = Object.fromEntries(
    [...block.matchAll(/"(\w+)": \("\w+", "(mdi:[\w-]+)"\)/g)].map((m) => [m[1], m[2]]),
  );
  const fuels = Object.fromEntries(
    [...cardSource.match(/const FUELS = \{([\s\S]*?)\n\};/)[1].matchAll(
      /(\w+): \{ icon: "(mdi:[\w-]+)"/g,
    )].map((m) => [m[1], m[2]]),
  );
  assert.ok(Object.keys(registry).length > 10, "registry parse failed");
  assert.deepEqual(fuels, registry);
});


test("_byIdSuffix matches translation_key, so old/renamed entity_ids still bind", () => {
  // Existing installs carry "..._opening_hours_osm" (old "Opening Hours (OSM)"
  // name) and users may rename entities: the translation_key is the stable key.
  const Stub = extractMethods(["_deviceEntities", "_byIdSuffix", "_openState"]);
  const hass = {
    entities: {
      "sensor.shell_opening_hours_osm": {
        entity_id: "sensor.shell_opening_hours_osm",
        device_id: "dev1",
        platform: DOMAIN,
        translation_key: "opening_hours",
      },
      "sensor.my_custom_name": {
        entity_id: "sensor.my_custom_name",
        device_id: "dev1",
        platform: DOMAIN,
        translation_key: "working_hours",
      },
      "binary_sensor.open_now": {
        entity_id: "binary_sensor.open_now",
        device_id: "dev1",
        platform: DOMAIN,
        translation_key: "is_open",
      },
      // A different translation_key whose entity_id happens to end in a suffix
      // must NOT be picked by the tail fallback.
      "sensor.shell_x_phone": {
        entity_id: "sensor.shell_x_phone",
        device_id: "dev1",
        platform: DOMAIN,
        translation_key: "website",
      },
    },
    states: {
      "sensor.shell_opening_hours_osm": { entity_id: "sensor.shell_opening_hours_osm", state: "Mo-Su 08:00-22:00" },
      "sensor.my_custom_name": { entity_id: "sensor.my_custom_name", state: "08:00-22:00" },
      "binary_sensor.open_now": { entity_id: "binary_sensor.open_now", state: "on" },
      "sensor.shell_x_phone": { entity_id: "sensor.shell_x_phone", state: "https://x" },
    },
  };
  const c = new Stub({ hass });
  c._config = { device: "dev1" };
  assert.equal(c._byIdSuffix("opening_hours", "sensor.").state, "Mo-Su 08:00-22:00");
  assert.equal(c._byIdSuffix("working_hours", "sensor.").state, "08:00-22:00");
  assert.equal(c._openState().state, "on");
  assert.equal(c._byIdSuffix("phone", "sensor."), undefined);
  assert.equal(c._byIdSuffix("opening_hours", "binary_sensor."), undefined);
});

test("card info/facility keys are real entity translation keys", async () => {
  // Rows bind by translation_key: every INFO_FIELDS / FACILITIES suffix must
  // exist in strings.json, else the row can never render.
  const { readFileSync } = await import("node:fs");
  const strings = JSON.parse(
    readFileSync(
      new URL("../../custom_components/fuelcompare_ie/strings.json", import.meta.url),
      "utf8",
    ),
  ).entity;
  const pick = (name) =>
    [...cardSource.match(new RegExp(`const ${name} = \\[([\\s\\S]*?)\\n\\];`))[1].matchAll(
      /suffix: "(\w+)"/g,
    )].map((m) => m[1]);
  const info = pick("INFO_FIELDS");
  const facilities = pick("FACILITIES");
  assert.ok(info.length >= 8 && facilities.length >= 8, "parse failed");
  for (const k of info) assert.ok(k in strings.sensor, `INFO_FIELDS ${k}`);
  for (const k of facilities) assert.ok(k in strings.binary_sensor, `FACILITIES ${k}`);
});

test("every shipped INFO_FIELDS row renders when its entity has a value", () => {
  // Locks the card ↔ integration contract end to end: with the SHIPPED field
  // list, an entity per translation_key (odd entity_ids on purpose) → a row.
  const shipped = new Function(
    `return ${cardSource.match(/const INFO_FIELDS = (\[[\s\S]*?\n\]);/)[1]}`,
  )();
  const saved = globalThis.INFO_FIELDS;
  globalThis.INFO_FIELDS = shipped;
  try {
    const entities = {};
    const states = {};
    for (const f of shipped) {
      const id = `sensor.renamed_${f.suffix}_x`;
      entities[id] = { entity_id: id, device_id: "d", platform: DOMAIN, translation_key: f.suffix };
      states[id] = { entity_id: id, state: f.kind === "url" ? "https://example.org" : "v" };
    }
    const Stub = extractMethods(["_deviceEntities", "_byIdSuffix", "_hasValue", "_infoRows"]);
    const c = new Stub({ hass: { entities, states } });
    c._config = { device: "d" };
    assert.deepEqual(
      c._infoRows().map((r) => r.label),
      shipped.map((f) => f.label),
    );
  } finally {
    globalThis.INFO_FIELDS = saved;
  }
});
