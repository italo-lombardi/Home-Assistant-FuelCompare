/**
 * Fuel Compare Card
 * Custom Lovelace card for the Home Assistant Fuel Compare integration.
 * Renders one configured fuel station (an HA device) as a fancy price board:
 * brand header, open/closed pill, and a tile per fuel with price, currency,
 * price-movement arrow (up/down/flat) and a stale badge.
 *
 * No build step: this is the final artifact, served by the integration from
 * custom_components/fuelcompare_ie/frontend/ and auto-registered as a Lovelace
 * resource. Bump CARD_VERSION only when the card itself changes.
 */

const CARD_VERSION = "0.8.1";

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
  cng: { icon: "mdi:gas-cylinder", label: "CNG" },
  lpg: { icon: "mdi:propane-tank", label: "LPG" },
  e10: { icon: "mdi:leaf", label: "E10" },
  e85: { icon: "mdi:leaf", label: "E85" },
  premium_unleaded: { icon: "mdi:gas-station", label: "Premium Unleaded" },
  premium_diesel: { icon: "mdi:gas-station-outline", label: "Premium Diesel" },
  unleaded_servito: { icon: "mdi:gas-station", label: "Unleaded (Servito)" },
  diesel_servito: { icon: "mdi:gas-station-outline", label: "Diesel (Servito)" },
  adblue: { icon: "mdi:water", label: "AdBlue" },
};
const FUEL_KEYS = Object.keys(FUELS);
const DOMAIN = "fuelcompare_ie";

const HISTORY_DAYS = 7;

// Signed price change at the card's display precision (max 3 decimals), or ""
// when the move is too small to show (|change| < 0.0005 would render "-0.00"
// next to a coloured arrow). The tile then shows the flat "unchanged" marker.
function formatDelta(change) {
  if (!Number.isFinite(change) || Math.round(Math.abs(change) * 1000) === 0) return "";
  return `${change > 0 ? "+" : ""}${change.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 3,
  })}`;
}

// Build an SVG polyline "x,y x,y …" for a sparkline from a series of numbers,
// scaled to fit a w×h box (y inverted so higher price = higher on screen).
// Pure + exported-ish for unit testing. Returns "" for < 2 points.
function sparklinePoints(values, w, h, pad = 1) {
  const nums = (values || []).filter((v) => typeof v === "number" && isFinite(v));
  if (nums.length < 2) return "";
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  const span = max - min || 1; // flat series → a centred flat line
  const stepX = (w - 2 * pad) / (nums.length - 1);
  return nums
    .map((v, i) => {
      const x = pad + i * stepX;
      const y = pad + (h - 2 * pad) * (1 - (v - min) / span);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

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
    return {
      hass: {},
      _config: {},
      _expanded: { state: true },
      _history: { state: true },
    };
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
    this._config = {
      show_movement: true,
      show_status: true,
      show_history: true,
      details_expanded: false,
      ...config,
    };
    // Seed the collapsible More-info state from config: default collapsed,
    // or start expanded when details_expanded is on.
    this._expanded = this._config.details_expanded === true;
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

  // ── price history (sparkline) ───────────────────────────────────────────────

  // Lit lifecycle: after a render, fetch history if the device changed. Guarded
  // by a key so it does NOT refetch on every hass state tick (only when the set
  // of price entities changes), and skipped entirely when show_history is off.
  updated() {
    if (this._config && this._config.show_history !== false) {
      this._maybeFetchHistory();
    }
  }

  async _maybeFetchHistory() {
    if (!this.hass || !this._config || !this._config.device) return;
    const priceEntities = FUEL_KEYS.map((k) => this._priceState(k))
      .filter(Boolean)
      .map((st) => st.entity_id);
    const key = `${this._config.device}|${priceEntities.sort().join(",")}`;
    if (!priceEntities.length || key === this._historyKey) return;
    this._historyKey = key; // claim before await so concurrent renders don't re-enter

    const end = new Date();
    const start = new Date(end.getTime() - HISTORY_DAYS * 86400000);
    try {
      const stats = await this.hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        statistic_ids: priceEntities,
        period: "hour",
        types: ["mean"],
      });
      const out = {};
      for (const eid of priceEntities) {
        const series = (stats && stats[eid]) || [];
        out[eid] = series
          .map((p) => (typeof p.mean === "number" ? p.mean : null))
          .filter((v) => v !== null);
      }
      this._history = out;
    } catch (err) {
      // Recorder/statistics unavailable — leave history empty, no crash.
      this._history = {};
    }
  }

  _renderSparklines() {
    if (this._config.show_history === false) return "";
    const series = [];
    for (const key of FUEL_KEYS) {
      const st = this._priceState(key);
      if (!st) continue;
      const vals = (this._history && this._history[st.entity_id]) || [];
      series.push({ key, label: FUELS[key].label, vals });
    }
    if (series.length === 0) return "";
    const anyData = series.some((s) => s.vals.length >= 2);
    return html`
      <div class="spark-block">
        <div class="spark-head">Price history (${HISTORY_DAYS}d)</div>
        ${anyData
          ? series.map((s) => this._sparkRow(s))
          : html`<div class="spark-empty">No history yet — it builds as Home
              Assistant records prices over time.</div>`}
      </div>
    `;
  }

  _sparkRow(s) {
    const pts = sparklinePoints(s.vals, 120, 24);
    if (!pts) return "";
    const last = s.vals[s.vals.length - 1];
    const first = s.vals[0];
    const cls = last > first ? "up" : last < first ? "down" : "flat";
    return html`
      <div class="spark-row">
        <span class="spark-label">${s.label}</span>
        <svg class="spark ${cls}" viewBox="0 0 120 24" preserveAspectRatio="none">
          <polyline points=${pts}></polyline>
        </svg>
      </div>
    `;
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
    const sparklines = this._renderSparklines();
    if (rows.length === 0 && chips.length === 0 && sparklines === "") return "";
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
              ${sparklines}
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
    // Show the signed change amount next to the arrow, so movement is actually
    // legible (an arrow alone is easy to miss). A move below display precision
    // is shown as unchanged rather than a coloured arrow beside "-0.00".
    const delta = formatDelta(t.change);
    let dir = this._config.show_movement ? t.direction : null;
    if (!delta && (dir === "up" || dir === "down")) dir = "unchanged";
    const arrow =
      dir === "up" ? "▲" : dir === "down" ? "▼" : dir === "unchanged" ? "▬" : "";
    const dirClass =
      dir === "up" ? "up" : dir === "down" ? "down" : dir === "unchanged" ? "flat" : "";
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
      .spark-block {
        margin-top: 12px;
      }
      .spark-head {
        font-size: 0.75rem;
        font-weight: 600;
        color: var(--secondary-text-color);
        margin-bottom: 6px;
      }
      .spark-empty {
        font-size: 0.8rem;
        color: var(--secondary-text-color);
      }
      .spark-row {
        display: flex;
        align-items: center;
        gap: 8px;
        margin: 4px 0;
      }
      .spark-label {
        font-size: 0.75rem;
        color: var(--secondary-text-color);
        width: 92px;
        flex: 0 0 auto;
      }
      svg.spark {
        flex: 1 1 auto;
        height: 24px;
        width: 100%;
      }
      svg.spark polyline {
        fill: none;
        stroke-width: 1.5;
        vector-effect: non-scaling-stroke;
        stroke: var(--secondary-text-color);
      }
      svg.spark.up polyline {
        stroke: #c62828;
      }
      svg.spark.down polyline {
        stroke: #2e7d32;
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
      toggles.push({ name: "show_history", selector: { boolean: {} } });
    }
    if (this._hasOpenState()) {
      toggles.push({ name: "show_status", selector: { boolean: {} } });
    }
    // Always offered — controls whether the More-info section starts expanded.
    toggles.push({ name: "details_expanded", selector: { boolean: {} } });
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
      show_history: "Show price history",
      show_status: "Show open/closed",
      details_expanded: "Expand details by default",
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
