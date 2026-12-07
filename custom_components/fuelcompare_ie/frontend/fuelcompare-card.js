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

// Station info sensors that can appear under the "more info" toggle, by the
// tail of their entity_id (translation_key). kind drives how the value shows.
const INFO_FIELDS = [
  { suffix: "address", label: "Address", kind: "text" },
  { suffix: "county", label: "County", kind: "text" },
  { suffix: "location", label: "Location", kind: "text" },
  { suffix: "phone", label: "Phone", kind: "tel" },
  { suffix: "website", label: "Website", kind: "url" },
  { suffix: "opening_hours", label: "Opening hours", kind: "text" },
  { suffix: "working_hours", label: "Working hours", kind: "text" },
  { suffix: "price_confidence", label: "Price confidence", kind: "text" },
  { suffix: "price_last_updated", label: "Price updated (source)", kind: "timestamp" },
  { suffix: "last_successful_fetch", label: "Last fetched", kind: "timestamp" },
];

// Facility binary_sensors shown as chips when present + "on".
const FACILITIES = [
  { suffix: "has_shop", label: "Shop", icon: "mdi:shopping" },
  { suffix: "has_toilet", label: "Toilet", icon: "mdi:toilet" },
  { suffix: "has_car_wash", label: "Car wash", icon: "mdi:car-wash" },
  { suffix: "has_atm", label: "ATM", icon: "mdi:atm" },
  { suffix: "has_electric_charging", label: "EV charging", icon: "mdi:ev-station" },
  { suffix: "has_disabled_access", label: "Accessible", icon: "mdi:wheelchair-accessibility" },
  { suffix: "accepts_cash", label: "Cash", icon: "mdi:cash" },
  { suffix: "accepts_cards", label: "Cards", icon: "mdi:credit-card" },
  { suffix: "accepts_contactless", label: "Contactless", icon: "mdi:contactless-payment" },
];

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
    return { hass: {}, _config: {}, _expanded: { state: true } };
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

  // Live states for this device's entities. We bind off LIVE STATE, not the
  // entity-registry unique_id: the frontend hass.entities registry does NOT
  // carry unique_id, so matching on it finds nothing (the "No fuel prices"
  // bug). The price sensors expose a `fuel_type` state attribute, which IS
  // frontend-visible, so that is the reliable key.
  _deviceStates() {
    const out = [];
    for (const e of this._deviceEntities()) {
      const st = this.hass.states[e.entity_id];
      if (st) out.push(st);
    }
    return out;
  }

  // The price state for a fuel key, matched by its `fuel_type` attribute.
  _priceState(fuelKey) {
    return this._deviceStates().find(
      (st) => st.attributes && st.attributes.fuel_type === fuelKey
    );
  }

  // A non-price entity (brand / provider label / is_open) by the tail of its
  // entity_id. Best-effort: entity_ids are user-renameable, but default names
  // carry the translation key, which is enough for the header extras. Prefer
  // binary_sensor device_class for the open state so a rename can't hide it.
  _byIdSuffix(suffix, domainPrefix) {
    for (const e of this._deviceEntities()) {
      if (domainPrefix && !e.entity_id.startsWith(domainPrefix)) continue;
      if (e.entity_id.endsWith(`_${suffix}`)) return this.hass.states[e.entity_id];
    }
    return undefined;
  }

  _openState() {
    // Match the open binary_sensor by its entity_id tail. The shipped
    // StationIsOpenBinarySensor sets no device_class, so the entity_id suffix
    // (translation_key `is_open` → sensor id ends `_is_open`) is the handle.
    for (const e of this._deviceEntities()) {
      if (e.entity_id.startsWith("binary_sensor.") && /_is_open$/.test(e.entity_id)) {
        return this.hass.states[e.entity_id];
      }
    }
    return undefined;
  }

  _deviceName() {
    const dev = this.hass?.devices?.[this._config.device];
    return this._config.title || dev?.name_by_user || dev?.name || "Fuel Compare";
  }

  // Open HA's more-info dialog for an entity — the standard click behaviour,
  // same event the built-in cards fire.
  _moreInfo(entityId) {
    if (typeof entityId !== "string" || !entityId) return;
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        detail: { entityId },
        bubbles: true,
        composed: true,
      })
    );
  }

  _toggleExpanded() {
    this._expanded = !this._expanded;
  }

  // A usable http(s) URL or null. Guards against provider-supplied
  // "javascript:"/"data:" schemes — Lit does NOT sanitize an href, so only an
  // explicit http(s) value is allowed to become a link; anything else renders
  // as plain text by the caller.
  _safeUrl(raw) {
    if (typeof raw !== "string") return null;
    return /^https?:\/\//i.test(raw.trim()) ? raw.trim() : null;
  }

  _hasValue(st) {
    return (
      st &&
      st.state != null &&
      st.state !== "" &&
      st.state !== "unknown" &&
      st.state !== "unavailable"
    );
  }

  // Present info rows: {label, kind, value, entity_id}. Only fields whose
  // sensor exists on the device AND has a non-empty value are returned.
  _infoRows() {
    const rows = [];
    for (const f of INFO_FIELDS) {
      const st = this._byIdSuffix(f.suffix, "sensor.");
      if (this._hasValue(st)) {
        rows.push({ label: f.label, kind: f.kind, value: st.state, entity_id: st.entity_id });
      }
    }
    return rows;
  }

  // Facility chips that are present AND currently "on".
  _facilityChips() {
    const chips = [];
    for (const f of FACILITIES) {
      const st = this._byIdSuffix(f.suffix, "binary_sensor.");
      if (st && st.state === "on") {
        chips.push({ label: f.label, icon: f.icon });
      }
    }
    return chips;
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
    for (const key of FUEL_KEYS) {
      const st = this._priceState(key);
      if (!st) continue;
      const val = Number(st.state);
      if (
        st.state == null ||
        st.state === "unknown" ||
        st.state === "unavailable" ||
        Number.isNaN(val)
      ) {
        continue;
      }
      tiles.push({
        key,
        entity_id: st.entity_id,
        value: val,
        unit: st.attributes.unit_of_measurement || "",
        direction: st.attributes.price_direction || null,
        change: st.attributes.price_change,
        stale: st.attributes.price_is_stale === true,
        icon: FUELS[key].icon,
        label: FUELS[key].label,
      });
    }

    const brand = this._byIdSuffix("brand", "sensor.");
    const provider = this._byIdSuffix("provider_label", "sensor.");
    const isOpen = this._openState();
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
        ${this._renderMoreInfo()}
      </ha-card>
    `;
  }

  _renderMoreInfo() {
    const rows = this._infoRows();
    const chips = this._facilityChips();
    if (rows.length === 0 && chips.length === 0) return "";
    return html`
      <div class="more">
        <button
          class="more-toggle"
          aria-expanded=${this._expanded ? "true" : "false"}
          @click=${this._toggleExpanded}
        >
          <ha-icon icon="mdi:chevron-${this._expanded ? "up" : "down"}"></ha-icon>
          ${this._expanded ? "Hide details" : "More info"}
        </button>
        ${this._expanded
          ? html`<div class="more-body">
              ${rows.length
                ? html`<table class="info">
                    ${rows.map(
                      (r) => html`<tr>
                        <td class="k">${r.label}</td>
                        <td class="v">${this._renderInfoValue(r)}</td>
                      </tr>`
                    )}
                  </table>`
                : ""}
              ${chips.length
                ? html`<div class="chips">
                    ${chips.map(
                      (c) => html`<span class="chip"
                        ><ha-icon icon="${c.icon}"></ha-icon>${c.label}</span
                      >`
                    )}
                  </div>`
                : ""}
            </div>`
          : ""}
      </div>
    `;
  }

  _renderInfoValue(r) {
    if (r.kind === "url") {
      const url = this._safeUrl(r.value);
      // Only a verified http(s) URL becomes a link; anything else is text
      // (prevents a provider-supplied javascript:/data: href from executing).
      return url
        ? html`<a href=${url} target="_blank" rel="noopener noreferrer"
            >${r.value}</a
          >`
        : html`${r.value}`;
    }
    if (r.kind === "tel") {
      // Allow a tel: link only for a plain phone-number-shaped string.
      return /^[+0-9()\-\s]+$/.test(r.value)
        ? html`<a href=${`tel:${r.value.replace(/\s+/g, "")}`}>${r.value}</a>`
        : html`${r.value}`;
    }
    if (r.kind === "timestamp") {
      // The TIMESTAMP sensors carry an ISO datetime. Render a live relative
      // time ("2 hours ago"), with the full absolute timestamp on hover —
      // ha-relative-time is HA's own element, used by the built-in cards.
      const d = new Date(r.value);
      if (Number.isNaN(d.getTime())) return html`${r.value}`;
      return html`<ha-relative-time
        .hass=${this.hass}
        .datetime=${d}
        title=${d.toLocaleString()}
      ></ha-relative-time>`;
    }
    return html`${r.value}`;
  }

  _tile(t) {
    const dir = this._config.show_movement ? t.direction : null;
    const arrow =
      dir === "up" ? "▲" : dir === "down" ? "▼" : dir === "unchanged" ? "▬" : "";
    const dirClass =
      dir === "up" ? "up" : dir === "down" ? "down" : dir === "unchanged" ? "flat" : "";
    // Show the signed change amount next to the arrow when we have a non-zero
    // delta, so movement is actually legible (an arrow alone is easy to miss).
    const delta =
      typeof t.change === "number" && t.change !== 0
        ? `${t.change > 0 ? "+" : ""}${t.change.toLocaleString(undefined, {
            minimumFractionDigits: 2,
            maximumFractionDigits: 3,
          })}`
        : "";
    const price = t.value.toLocaleString(undefined, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 3,
    });
    return html`
      <div
        class="tile ${t.stale ? "stale" : ""}"
        role="button"
        tabindex="0"
        title="Show details"
        @click=${() => this._moreInfo(t.entity_id)}
        @keydown=${(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            this._moreInfo(t.entity_id);
          }
        }}
      >
        <div class="tile-top">
          <ha-icon icon="${t.icon}"></ha-icon>
          ${t.stale ? html`<span class="badge" title="Price may be stale">stale</span>` : ""}
        </div>
        <div class="price">
          ${t.unit ? html`<span class="cur">${t.unit}</span>` : ""}${price}
        </div>
        ${arrow
          ? html`<div class="movement ${dirClass}">
              <span class="arrow">${arrow}</span>${delta
                ? html`<span class="delta">${delta}</span>`
                : ""}
            </div>`
          : ""}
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
        cursor: pointer;
        transition: transform 0.1s ease;
      }
      .tile:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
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
      .movement {
        display: flex;
        align-items: center;
        gap: 3px;
        font-size: 0.8rem;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
      }
      .movement.up {
        color: #c62828;
      }
      .movement.down {
        color: #2e7d32;
      }
      .movement.flat {
        color: var(--secondary-text-color);
      }
      .arrow {
        font-size: 0.85rem;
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
      .more {
        margin-top: 12px;
        border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
        padding-top: 8px;
      }
      .more-toggle {
        display: flex;
        align-items: center;
        gap: 4px;
        background: none;
        border: none;
        color: var(--primary-color);
        font-size: 0.85rem;
        font-weight: 600;
        cursor: pointer;
        padding: 4px 0;
      }
      .more-body {
        margin-top: 8px;
      }
      table.info {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.85rem;
      }
      table.info td {
        padding: 4px 0;
        vertical-align: top;
      }
      table.info .k {
        color: var(--secondary-text-color);
        white-space: nowrap;
        padding-right: 12px;
        width: 1%;
      }
      table.info .v {
        word-break: break-word;
      }
      table.info a {
        color: var(--primary-color);
      }
      .chips {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 10px;
      }
      .chip {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        font-size: 0.75rem;
        padding: 3px 8px;
        border-radius: 999px;
        background: var(--secondary-background-color);
        color: var(--primary-text-color);
      }
      .chip ha-icon {
        --mdc-icon-size: 16px;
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

  // Entities of the currently-selected device on our platform (for deciding
  // which toggles are relevant).
  _selectedDeviceEntities() {
    const dev = this._config && this._config.device;
    if (!dev || !this.hass) return [];
    return Object.values(this.hass.entities || {}).filter(
      (e) => e.device_id === dev && e.platform === DOMAIN
    );
  }

  _hasOpenState() {
    return this._selectedDeviceEntities().some(
      (e) => e.entity_id.startsWith("binary_sensor.") && /_is_open$/.test(e.entity_id)
    );
  }

  _hasPrices() {
    // Movement is a property of the price sensors; show the toggle whenever the
    // station has any price entity (the movement attrs themselves only populate
    // after the second poll, so a stricter gate would flicker).
    return this._selectedDeviceEntities().some((e) => {
      const st = this.hass.states[e.entity_id];
      return st && st.attributes && typeof st.attributes.fuel_type === "string";
    });
  }

  _schema() {
    // Only offer a toggle when the selected station actually has that data.
    const toggles = [];
    if (this._hasPrices()) {
      toggles.push({ name: "show_movement", selector: { boolean: {} } });
    }
    if (this._hasOpenState()) {
      toggles.push({ name: "show_status", selector: { boolean: {} } });
    }
    const schema = [
      {
        name: "device",
        required: true,
        selector: { device: { integration: DOMAIN } },
      },
      { name: "title", selector: { text: {} } },
    ];
    if (toggles.length) {
      schema.push({ type: "grid", name: "", schema: toggles });
    }
    return schema;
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
