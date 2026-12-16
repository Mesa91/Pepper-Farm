/* Pepper Farm - scheda per la dashboard (stile "vetro blu").
 *
 * Esempio (YAML):
 *   type: custom:pepper-farm-card
 *   title: Peperoncini        # facoltativo
 *   compact: false            # true = una riga sola, per i popup della Home
 *
 * Un tocco sulla scheda apre l'interfaccia completa di Pepper Farm (solo per gli amministratori).
 * La scheda legge `pepper_farm/summary`, un comando di sola lettura: funziona anche per chi non è admin.
 */

const PF_PATH = "/pepper-farm";
const PF_REFRESH_MS = 20000;

const pfEsc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pfNum = (v, d = 1) => (v === null || v === undefined || Number.isNaN(Number(v)) ? "–" : Number(v).toFixed(d));
const pfDate = (iso) => (iso ? new Date(iso).toLocaleDateString("it-IT", { day: "numeric", month: "short" }) : "");
const pfTime = (iso) => (iso ? new Date(iso).toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" }) : "");

const PF_CSS = `
:host { display:block; }
* { box-sizing:border-box; }
ha-card, .card { display:block; position:relative; overflow:hidden; color:#e8f1ff; cursor:default;
  background: radial-gradient(420px 220px at 10% -20%, #1d4f99 0%, rgba(29,79,153,0) 65%), rgba(12,30,64,.82);
  border:1px solid rgba(120,180,255,.22); border-radius:20px; padding:14px 16px;
  box-shadow:0 8px 28px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.06);
  font-family: var(--paper-font-body1_-_font-family, Roboto, system-ui, sans-serif); }
.card.tap { cursor:pointer; }
.card.tap:hover { border-color:rgba(130,200,255,.5); box-shadow:0 8px 28px rgba(0,0,0,.35), 0 0 18px rgba(80,170,255,.25); }
.card.alert { border-color:rgba(255,110,120,.7); animation:pf-neon 2.6s ease-in-out infinite; }
@keyframes pf-neon { 0%,100% { box-shadow:0 0 6px rgba(255,80,95,.25); } 50% { box-shadow:0 0 20px rgba(255,80,95,.6); } }
.head { display:flex; align-items:center; gap:8px; margin-bottom:10px; }
.head h2 { margin:0; font-size:1rem; font-weight:600; flex:1; text-shadow:0 0 14px rgba(92,200,255,.4); }
.head .go { opacity:.55; font-size:1.1rem; }
.kv { display:grid; grid-template-columns:repeat(auto-fit,minmax(70px,1fr)); gap:8px; margin-bottom:8px; }
.kv div { background:rgba(8,20,44,.5); border-radius:12px; padding:7px 10px; }
.kv b { display:block; font-size:1.2rem; font-weight:600; }
.kv span { font-size:.7rem; opacity:.65; }
.pill { display:inline-block; padding:2px 9px; border-radius:999px; font-size:.74rem; background:rgba(90,150,255,.18); border:1px solid rgba(120,180,255,.3); margin:2px 4px 2px 0; }
.pill.on { background:rgba(60,200,140,.2); border-color:rgba(90,230,170,.6); color:#bff5dc; }
.pill.warn { background:rgba(255,170,60,.18); border-color:rgba(255,190,90,.6); color:#ffe1b0; }
.pill.bad { background:rgba(255,80,90,.2); border-color:rgba(255,110,120,.7); color:#ffd0d4; }
.note { font-size:.8rem; opacity:.72; margin-top:6px; }
.empty { opacity:.65; font-size:.88rem; padding:6px 0; }
.compact { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.compact .t { font-weight:600; }
`;

class PepperFarmCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._data = null;
    this._error = null;
    this._hass = null;
    this.shadowRoot.addEventListener("click", () => this._open());
  }

  static getStubConfig() { return { title: "Peperoncini" }; }

  setConfig(config) {
    this._config = { title: "Pepper Farm", compact: false, path: PF_PATH, ...(config || {}) };
    this._render();
  }

  getCardSize() { return this._config.compact ? 1 : 3; }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
    else this._render();
  }

  connectedCallback() {
    this._timer = setInterval(() => this._load(), PF_REFRESH_MS);
    if (this._hass) this._load();
  }
  disconnectedCallback() { clearInterval(this._timer); }

  async _load() {
    if (!this._hass) return;
    try {
      this._data = await this._hass.callWS({ type: "pepper_farm/summary" });
      this._error = null;
    } catch (err) {
      this._error = (err && err.message) || "Pepper Farm non risponde";
    }
    this._render();
  }

  _canOpen() { return !!(this._hass && this._hass.user && this._hass.user.is_admin); }

  _open() {
    if (!this._canOpen()) return;
    const path = this._config.path || PF_PATH;
    window.history.pushState(null, "", path);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false }, bubbles: true, composed: true }));
  }

  _pill(label, on) {
    if (on === null || on === undefined) return "";
    return `<span class="pill ${on ? "on" : ""}">${pfEsc(label)} ${on ? "accesa" : "spenta"}</span>`;
  }

  _render() {
    const c = this._config, d = this._data;
    const title = pfEsc(c.title || "Pepper Farm");
    const tap = this._canOpen();
    let body;
    if (!d) {
      body = `<div class="empty">${this._error ? pfEsc(this._error) : "Carico Pepper Farm…"}</div>`;
    } else if (c.compact) {
      body = `<div class="compact"><span class="t">🌶️ ${title}</span>
        <span>${pfNum(d.air_temp)}° · ${pfNum(d.air_rh, 0)}%</span>
        <span>${d.plants.total} piante</span>
        ${d.fert_due ? `<span class="pill warn">🧪 ${d.fert_due}</span>` : ""}
        ${d.alerts ? `<span class="pill bad">⚠️ ${d.alerts}</span>` : ""}</div>`;
    } else {
      const next = d.next_milestone;
      body = `<div class="kv">
          <div><b>${pfNum(d.air_temp)}°</b><span>Aria serra</span></div>
          <div><b>${pfNum(d.air_rh, 0)}%</b><span>Umidità</span></div>
          <div><b>${d.plants.total}</b><span>Piante (${d.plants.indoor} dentro, ${d.plants.outdoor} fuori)</span></div>
        </div>
        <div>${this._pill("Lampada", d.lamp_on)}${this._pill("Tappetini", d.mats_on)}${this._pill("Umidificatore", d.humidifier_on)}${d.heater_on != null ? this._pill("Riscaldatore", d.heater_on) : ""}
          ${d.valve_on ? `<span class="pill on">💧 Irriga</span>` : ""}
          ${d.fert_due ? `<span class="pill warn">🧪 Da concimare: ${d.fert_due}</span>` : ""}
          ${d.alerts ? `<span class="pill bad">⚠️ ${pfEsc(d.alert_text || "Allarme")}${d.alerts > 1 ? ` (+${d.alerts - 1})` : ""}</span>` : ""}</div>
        ${next ? `<div class="note">Prossimo: <b>${pfEsc(next.batch)}</b> – ${pfEsc(next.label)} (${pfDate(next.date)})</div>` : ""}
        ${d.next_watering ? `<div class="note">Prossima irrigazione: ${pfDate(d.next_watering)} ${pfTime(d.next_watering)}</div>` : ""}`;
    }
    this.shadowRoot.innerHTML = `<style>${PF_CSS}</style>
      <ha-card class="card ${tap ? "tap" : ""} ${d && d.alerts ? "alert" : ""}">
        ${c.compact ? "" : `<div class="head"><h2>🌶️ ${title}</h2>${tap ? `<span class="go">›</span>` : ""}</div>`}
        ${body}
      </ha-card>`;
  }
}

if (!customElements.get("pepper-farm-card")) customElements.define("pepper-farm-card", PepperFarmCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((x) => x.type === "pepper-farm-card")) {
  window.customCards.push({
    type: "pepper-farm-card",
    name: "Pepper Farm",
    description: "Riepilogo di serra, piante e irrigazione; un tocco apre l'interfaccia completa.",
  });
}
