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
import { cardSource, extractMethods } from "./_cardsrc.mjs";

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
  const Stub = extractMethods(["_deviceEntities", "_openState"]);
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
