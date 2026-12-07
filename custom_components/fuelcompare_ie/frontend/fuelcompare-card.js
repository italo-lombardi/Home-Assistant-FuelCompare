/**
 * Fuel Compare Card
 * Custom Lovelace card for the Home Assistant Fuel Compare integration.
 * Renders one configured fuel station (an HA device) as a fancy price board:
 * brand header, open/closed pill, and a tile per fuel with price, currency,
 * price-movement arrow (up/down/flat) and a stale badge.
 *
 * No build step: this is the final artifact, served by the integration from
 * custom_components/fuelcompare_ie/frontend/ and auto-registered as a Lovelace
 * resource. Keep CARD_VERSION in sync with manifest.json "version".
 */

const CARD_VERSION = "0.7.5";

console.info(
  `%c FUELCOMPARE-CARD %c v${CARD_VERSION} `,
  "color: white; background: #2e7d32; font-weight: bold; padding: 2px 6px; border-radius: 3px 0 0 3px;",
  "color: #2e7d32; background: #e8f5e9; font-weight: bold; padding: 2px 6px; border-radius: 0 3px 3px 0;"
);

// Canonical no-build LitElement bootstrap — LitElement is reachable from an
// element HA always defines before custom card JS runs.
const LitElement = Object.getPrototypeOf(
  customElements.get("home-assistant-main") || customElements.get("hui-view")
);
const html = LitElement.prototype.html;
const css = LitElement.prototype.css;

// fuel key → { icon, label }. Mirrors _PRICE_SENSOR_REGISTRY in sensor.py.
const FUELS = {
  unleaded: { icon: "mdi:gas-station", label: "Unleaded" },
  petrol: { icon: "mdi:gas-station", label: "Petrol" },
  diesel: { icon: "mdi:gas-station-outline", label: "Diesel" },
  kerosene: { icon: "mdi:fire", label: "Kerosene" },
  cng: { icon: "mdi:molecule-co2", label: "CNG" },
  lpg: { icon: "mdi:propane-tank", label: "LPG" },
  e10: { icon: "mdi:leaf", label: "E10" },
  e85: { icon: "mdi:leaf", label: "E85" },
  premium_unleaded: { icon: "mdi:gas-station", label: "Premium Unleaded" },
  premium_diesel: { icon: "mdi:gas-station-outline", label: "Premium Diesel" },
  adblue: { icon: "mdi:water", label: "AdBlue" },
};
const FUEL_KEYS = Object.keys(FUELS);
const DOMAIN = "fuelcompare_ie";

window.customCards = window.customCards || [];
window.customCards.push({
  type: "fuelcompare-card",
  name: "Fuel Compare Card",
  description:
    "Fancy fuel-price board for a Fuel Compare station: per-fuel tiles with price-movement arrows, open/closed status and brand.",
  preview: true,
  documentationURL:
    "https://github.com/italo-lombardi/Home-Assistant-FuelCompare",
});

class FuelCompareCard extends LitElement {
  static get properties() {
    return { hass: {}, _config: {} };
  }

  // Minimal valid config so the card picker renders immediately: auto-pick the
  // first fuelcompare_ie device, else leave blank for the editor.
  static getStubConfig(hass) {
    let device = "";
    if (hass) {
      const ids = Object.values(hass.entities || {})
        .filter((e) => e.platform === DOMAIN && e.device_id)
        .map((e) => e.device_id);
      device = ids[0] || "";
    }
    return { type: "custom:fuelcompare-card", device };
  }

  static async getConfigElement() {
    await customElements.whenDefined("ha-form");
    return document.createElement("fuelcompare-card-editor");
  }

  setConfig(config) {
    if (!config || typeof config !== "object") {
      throw new Error("Invalid configuration");
    }
    this._config = { show_movement: true, show_status: true, ...config };
  }

  getCardSize() {
    return 3;
  }

  // ── data binding ──────────────────────────────────────────────────────────

  // All of a station's entities share device_id; price entities are
  // sensor.<...> with unique_id suffix == fuel key. We resolve via the entity
  // registry (hass.entities) filtered to this device + the fuelcompare_ie
  // platform, then read live state from hass.states.
  _deviceEntities() {
    const dev = this._config.device;
    if (!dev || !this.hass) return [];
    return Object.values(this.hass.entities || {}).filter(
      (e) => e.device_id === dev && e.platform === DOMAIN
    );
  }

  _entityBySuffix(suffix) {
    // unique_id is `${DOMAIN}_${station_id}_${suffix}`; match the tail.
    const ent = this._deviceEntities().find((e) =>
      (e.unique_id || "").endsWith(`_${suffix}`)
    );
    return ent ? this.hass.states[ent.entity_id] : undefined;
  }

  _deviceName() {
    const dev = this.hass?.devices?.[this._config.device];
    return this._config.title || dev?.name_by_user || dev?.name || "Fuel Compare";
  }

  render() {
    if (!this.hass || !this._config) return html``;
    if (!this._config.device) {
      return html`<ha-card
        ><div class="empty">Select a Fuel Compare station in the card
        editor.</div></ha-card
      >`;
    }

    // Collect the fuel price states that exist AND have a numeric value.
    const tiles = [];
    let currency = "";
    for (const key of FUEL_KEYS) {
      const st = this._entityBySuffix(key);
      if (!st) continue;
      const val = Number(st.state);
      if (st.state == null || st.state === "unknown" || st.state === "unavailable" || Number.isNaN(val)) {
        continue;
      }
      currency = currency || st.attributes.unit_of_measurement || "";
      tiles.push({
        key,
        value: val,
        unit: st.attributes.unit_of_measurement || "",
        direction: st.attributes.price_direction || null,
        change: st.attributes.price_change,
        stale: st.attributes.price_is_stale === true,
        icon: FUELS[key].icon,
        label: FUELS[key].label,
      });
    }

    const brand = this._entityBySuffix("brand");
    const provider = this._entityBySuffix("provider_label");
    const isOpen = this._entityBySuffix("is_open");
    const subtitle =
      (brand && brand.state && brand.state !== "unknown" ? brand.state : "") ||
      (provider && provider.state !== "unknown" ? provider.state : "");

    return html`
      <ha-card>
        <div class="header">
          <div class="titles">
            <div class="title">${this._deviceName()}</div>
            ${subtitle ? html`<div class="subtitle">${subtitle}</div>` : ""}
          </div>
          ${this._config.show_status && isOpen && (isOpen.state === "on" || isOpen.state === "off")
            ? html`<div class="pill ${isOpen.state === "on" ? "open" : "closed"}">
                ${isOpen.state === "on" ? "Open" : "Closed"}
              </div>`
            : ""}
        </div>
        ${tiles.length === 0
          ? html`<div class="empty">No fuel prices available yet.</div>`
          : html`<div class="grid">
              ${tiles.map((t) => this._tile(t))}
            </div>`}
      </ha-card>
    `;
  }

  _tile(t) {
    const dir = this._config.show_movement ? t.direction : null;
    const arrow =
      dir === "up" ? "▲" : dir === "down" ? "▼" : dir === "unchanged" ? "–" : "";
    const dirClass =
      dir === "up" ? "up" : dir === "down" ? "down" : dir === "unchanged" ? "flat" : "";
    const price = t.value.toLocaleString(undefined, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 3,
    });
    return html`
      <div class="tile ${t.stale ? "stale" : ""}">
        <div class="tile-top">
          <ha-icon icon="${t.icon}"></ha-icon>
          ${t.stale ? html`<span class="badge" title="Price may be stale">stale</span>` : ""}
        </div>
        <div class="price">
          ${t.unit ? html`<span class="cur">${t.unit}</span>` : ""}${price}
          ${arrow
            ? html`<span class="arrow ${dirClass}" title="${t.change ?? ""}">${arrow}</span>`
            : ""}
        </div>
        <div class="label">${t.label}</div>
      </div>
    `;
  }

  static get styles() {
    return css`
      ha-card {
        padding: 16px;
      }
      .header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 14px;
      }
      .title {
        font-size: 1.3rem;
        font-weight: 600;
        line-height: 1.2;
      }
      .subtitle {
        font-size: 0.85rem;
        color: var(--secondary-text-color);
      }
      .pill {
        font-size: 0.75rem;
        font-weight: 600;
        padding: 3px 10px;
        border-radius: 999px;
        text-transform: uppercase;
        letter-spacing: 0.04em;
      }
      .pill.open {
        color: #1b5e20;
        background: #c8e6c9;
      }
      .pill.closed {
        color: #b71c1c;
        background: #ffcdd2;
      }
      .grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
        gap: 10px;
      }
      .tile {
        background: var(--secondary-background-color);
        border-radius: 14px;
        padding: 12px;
        display: flex;
        flex-direction: column;
        gap: 4px;
        transition: transform 0.1s ease;
      }
      .tile:hover {
        transform: translateY(-2px);
      }
      .tile.stale {
        opacity: 0.6;
      }
      .tile-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        color: var(--state-icon-color, var(--primary-text-color));
      }
      .badge {
        font-size: 0.6rem;
        font-weight: 700;
        text-transform: uppercase;
        color: #e65100;
        background: #fff3e0;
        padding: 1px 6px;
        border-radius: 6px;
      }
      .price {
        font-size: 1.35rem;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
      }
      .cur {
        font-size: 0.85rem;
        font-weight: 600;
        color: var(--secondary-text-color);
        margin-right: 2px;
      }
      .arrow {
        font-size: 0.9rem;
        margin-left: 4px;
      }
      .arrow.up {
        color: #c62828;
      }
      .arrow.down {
        color: #2e7d32;
      }
      .arrow.flat {
        color: var(--secondary-text-color);
      }
      .label {
        font-size: 0.8rem;
        color: var(--secondary-text-color);
      }
      .empty {
        padding: 20px;
        text-align: center;
        color: var(--secondary-text-color);
      }
    `;
  }
}
customElements.define("fuelcompare-card", FuelCompareCard);

// ── Visual config editor ──────────────────────────────────────────────────────
class FuelCompareCardEditor extends LitElement {
  static get properties() {
    return { hass: {}, _config: {} };
  }

  setConfig(config) {
    this._config = config;
  }

  _schema() {
    return [
      {
        name: "device",
        required: true,
        selector: { device: { integration: DOMAIN } },
      },
      { name: "title", selector: { text: {} } },
      {
        type: "grid",
        name: "",
        schema: [
          { name: "show_movement", selector: { boolean: {} } },
          { name: "show_status", selector: { boolean: {} } },
        ],
      },
    ];
  }

  _label(schema) {
    return {
      device: "Station",
      title: "Title (optional)",
      show_movement: "Show price movement",
      show_status: "Show open/closed",
    }[schema.name] || schema.name;
  }

  render() {
    if (!this.hass || !this._config) return html``;
    return html`
      <ha-form
        .hass=${this.hass}
        .data=${this._config}
        .schema=${this._schema()}
        .computeLabel=${(s) => this._label(s)}
        @value-changed=${this._valueChanged}
      ></ha-form>
    `;
  }

  _valueChanged(ev) {
    const config = { type: "custom:fuelcompare-card", ...ev.detail.value };
    this.dispatchEvent(
      new CustomEvent("config-changed", { detail: { config } })
    );
  }
}
customElements.define("fuelcompare-card-editor", FuelCompareCardEditor);
