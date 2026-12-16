/* Pepper Farm - pannello per Home Assistant (nessuna dipendenza, stile "vetro blu") */

const STAGE_ORDER = ["germination", "seedling", "vegetative", "hardening", "outdoor", "fruiting", "done"];

const LAMP_REASON = {
  schedule: "Nel programma", off_hours: "Fuori orario", no_light: "Nessuna luce prevista",
  overheat: "Spenta per il caldo",
};
const MATS_REASON = {
  heating: "Sta riscaldando", satisfied: "Temperatura raggiunta", hold: "In mantenimento",
  no_demand: "Non servono", sensor_stale: "Sonda ferma: spenti", overheat: "Troppo caldo: spenti",
  locked: "In attesa che si raffreddi",
};
const HUMID_REASON = {
  humidifying: "Sta umidificando", satisfied: "Umidità raggiunta", hold: "In mantenimento",
  no_demand: "Non serve", sensor_stale: "Sensore fermo: spento", too_humid: "Troppo umido: spento",
  max_run: "Fermato: ha lavorato troppo", resting: "In riposo", cooldown: "Pausa breve",
};
const HEATER_REASON = {
  heating: "Sta scaldando l'aria", satisfied: "Temperatura raggiunta", hold: "In mantenimento",
  no_demand: "Non serve", sensor_stale: "Sensore fermo: spento", overheat: "Troppo caldo: spento",
  locked: "In attesa che si raffreddi", cooldown: "Pausa breve",
};
const DECISION = {
  scheduled: "Irrigato come da programma", forced: "Irrigato: terreno secco", hot: "Ciclo extra per il caldo",
  no_plants: "Nessuna pianta in giardino", paused: "In pausa", not_due: "Non era il giorno",
  rain: "Saltata: pioggia recente", rain_forecast: "Saltata: pioggia prevista",
  soil_wet: "Saltata: terreno umido", frost: "Saltata: rischio gelo", not_hot: "Nessun ciclo extra (non fa caldo)",
};
const RUN_REASON = { scheduled: "programmata", forced: "terreno secco", hot: "caldo", manual: "manuale" };

const GH_FIELDS = [
  ["greenhouse", "lamp_start", "Accensione lampada", "time", "Ora di inizio del fotoperiodo"],
  ["greenhouse", "light_hours_override", "Ore di luce fisse", "number", "Vuoto = secondo lo stadio", { nullable: true, min: 0, max: 24, step: 0.5 }],
  ["greenhouse", "substrate_override_c", "Temperatura substrato fissa (°C)", "number", "Vuoto = secondo lo stadio", { nullable: true, min: 10, max: 35, step: 0.5 }],
  ["greenhouse", "hysteresis_c", "Isteresi tappetini (°C)", "number", "Fascia attorno al valore obiettivo", { min: 0.2, max: 5, step: 0.1 }],
  ["greenhouse", "substrate_hard_max_c", "Limite massimo substrato (°C)", "number", "Oltre questo i tappetini si spengono (da 28 °C i semi si rovinano)", { min: 25, max: 40, step: 0.5 }],
  ["greenhouse", "air_hard_max_c", "Spegni la lampada sopra (°C)", "number", "Temperatura dell'aria", { min: 25, max: 40, step: 0.5 }],
  ["greenhouse", "air_resume_c", "Riaccendi sotto (°C)", "number", "Deve essere più bassa del limite", { min: 20, max: 38, step: 0.5 }],
  ["greenhouse", "sensor_stale_min", "Sonda ferma dopo (min)", "number", "Con sensori Zigbee metti 90", { min: 5, max: 240, step: 5 }],
  ["greenhouse", "alert_delay_min", "Ritardo allarmi aria (min)", "number", "Evita falsi allarmi", { min: 1, max: 120, step: 1 }],
  ["greenhouse", "leaf_offset_c", "Foglia più fredda dell'aria (°C)", "number", "Per il calcolo del VPD", { min: 0, max: 4, step: 0.5 }],
  ["greenhouse", "indoor_soil_low_pct", "Substrato asciutto sotto (%)", "number", "Per l'avviso di annaffiatura", { min: 5, max: 80, step: 1 }],
];
const HUMID_FIELDS = [
  ["greenhouse", "humidifier_target_pct", "Umidità obiettivo fissa (%)", "number", "0 = secondo lo stadio (circa 65% per le piantine)", { min: 0, max: 95, step: 1 }],
  ["greenhouse", "humidifier_band_pct", "Fascia attorno all'obiettivo (%)", "number", "Evita accensioni a ripetizione", { min: 1, max: 20, step: 1 }],
  ["greenhouse", "humidifier_max_run_min", "Funzionamento massimo (min)", "number", "Poi si ferma e ti avvisa (serbatoio vuoto?)", { min: 5, max: 240, step: 5 }],
  ["greenhouse", "humidifier_rest_min", "Riposo dopo lo stop (min)", "number", "", { min: 1, max: 120, step: 1 }],
];
const HEATER_FIELDS = [
  ["greenhouse", "heater_target_c", "Temperatura aria fissa (°C)", "number", "0 = secondo lo stadio (circa 22-24 °C). Sotto i 10 °C vale come 0", { min: 0, max: 35, step: 0.5 }],
  ["greenhouse", "heater_hysteresis_c", "Fascia attorno all'obiettivo (°C)", "number", "Acceso sotto, spento sopra: più larga = meno accensioni", { min: 0.5, max: 6, step: 0.5 }],
  ["greenhouse", "heater_hard_max_c", "Limite massimo aria (°C)", "number", "Oltre questo si spegne e riparte solo quando l'aria torna all'obiettivo", { min: 24, max: 40, step: 0.5 }],
  ["greenhouse", "heater_min_cycle_min", "Pausa minima tra accensioni (min)", "number", "Protegge il relè dagli scatti ravvicinati", { min: 1, max: 30, step: 1 }],
  ["greenhouse", "heater_stale_min", "Sensore aria fermo dopo (min)", "number", "Se l'aria non si aggiorna il riscaldatore si spegne. Con sensori Zigbee lenti alzalo", { min: 2, max: 90, step: 1 }],
  ["greenhouse", "heater_min_power_w", "Consumo minimo da acceso (W)", "number", "Solo se hai la misura del consumo", { min: 5, max: 200, step: 5 }],
];
const FERT_FIELDS = [
  ["fertilizer", "enabled", "Promemoria di concimazione", "checkbox", ""],
  ["fertilizer", "seedling_days", "Piantine: ogni (giorni)", "number", "In vaso una dose bassa ogni settimana", { min: 1, max: 60, step: 1 }],
  ["fertilizer", "vegetative_days", "Crescita: ogni (giorni)", "number", "", { min: 1, max: 60, step: 1 }],
  ["fertilizer", "hardening_days", "Indurimento: ogni (giorni)", "number", "", { min: 1, max: 60, step: 1 }],
  ["fertilizer", "outdoor_days", "In giardino, in vaso: ogni (giorni)", "number", "", { min: 1, max: 60, step: 1 }],
  ["fertilizer", "fruiting_days", "Fruttificazione, in vaso: ogni (giorni)", "number", "", { min: 1, max: 60, step: 1 }],
  ["fertilizer", "ground_days", "Piante in terra: ogni (giorni)", "number", "Basta un ammendante ogni tanto", { min: 7, max: 120, step: 1 }],
  ["fertilizer", "seedling_wait_days", "Prima dose dopo la nascita (giorni)", "number", "Circa alla quarta foglia", { min: 0, max: 60, step: 1 }],
  ["fertilizer", "wait_days", "Prima dose dopo un cambio di stadio (giorni)", "number", "", { min: 0, max: 30, step: 1 }],
  ["fertilizer", "remind_every_days", "Ripeti il promemoria ogni (giorni)", "number", "Se non segni «concimato»", { min: 1, max: 14, step: 1 }],
];
const NOTE_FIELDS = [
  ["notifications", "alerts", "Allarmi", "checkbox", ""],
  ["notifications", "milestones", "Promemoria del calendario", "checkbox", ""],
  ["notifications", "weather", "Avvisi meteo (gelo, trapianto)", "checkbox", ""],
  ["notifications", "irrigation", "Avvio di ogni irrigazione", "checkbox", ""],
  ["notifications", "cooldown_h", "Pausa tra allarmi uguali (ore)", "number", "", { min: 1, max: 48, step: 1 }],
];
const IRR_FIELDS = [
  ["irrigation", "times", "Orari", "text", "Separati da virgola, es. 06:30, 19:00"],
  ["irrigation", "minutes", "Durata (min)", "number", "", { min: 1, max: 120, step: 1 }],
  ["irrigation", "max_run_min", "Durata massima (min)", "number", "Tetto di sicurezza", { min: 1, max: 120, step: 1 }],
  ["irrigation", "every_days", "Ogni quanti giorni", "number", "1 = ogni giorno", { min: 1, max: 14, step: 1 }],
  ["irrigation", "rain_skip_mm", "Salta se piovuto (mm, 24 h)", "number", "", { min: 0, max: 50, step: 0.5 }],
  ["irrigation", "forecast_skip_mm", "Salta se prevista (mm)", "number", "", { min: 0, max: 50, step: 0.5 }],
  ["irrigation", "soil_skip_pct", "Salta se terreno sopra (%)", "number", "", { min: 10, max: 100, step: 1 }],
  ["irrigation", "soil_force_pct", "Irriga comunque sotto (%)", "number", "Terreno molto secco", { min: 0, max: 80, step: 1 }],
  ["irrigation", "frost_skip_c", "Salta con minime sotto (°C)", "number", "", { min: -5, max: 10, step: 0.5 }],
  ["irrigation", "hot_c", "Ciclo extra se max sopra (°C)", "number", "", { min: 25, max: 45, step: 0.5 }],
  ["irrigation", "hot_time", "Orario ciclo extra", "time", ""],
  ["irrigation", "hot_minutes", "Durata ciclo extra (min)", "number", "", { min: 1, max: 60, step: 1 }],
];
const CAL_FIELDS = [
  ["calendar", "notify_time", "Ora dei promemoria", "time", ""],
  ["calendar", "transplant_min_c", "Trapianto: minime almeno (°C)", "number", "", { min: 5, max: 20, step: 0.5 }],
  ["calendar", "transplant_days", "…per quanti giorni", "number", "", { min: 1, max: 7, step: 1 }],
  ["calendar", "hardening_min_c", "Indurimento: minime almeno (°C)", "number", "", { min: 3, max: 18, step: 0.5 }],
  ["calendar", "cold_alert_c", "Allarme freddo sotto (°C)", "number", "Per le piante in giardino", { min: 0, max: 15, step: 0.5 }],
];

const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, d = 1) => (v === null || v === undefined || Number.isNaN(Number(v)) ? "–" : Number(v).toFixed(d));
const dateIt = (iso) => (iso ? new Date(iso).toLocaleDateString("it-IT", { day: "numeric", month: "short" }) : "–");
const timeIt = (iso) => (iso ? new Date(iso).toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" }) : "–");
const dayTimeIt = (iso) => (iso ? `${dateIt(iso)} ${timeIt(iso)}` : "–");
const rich = (text) => esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\n/g, "<br>");

async function photoToJpegBase64(file, max = 1024) {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, max / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.85).split(",")[1];
}

const CSS = `
:host { display:block; min-height:100%; color:#e8f1ff; font-family: var(--paper-font-body1_-_font-family, Roboto, system-ui, sans-serif);
  background: radial-gradient(1200px 700px at 12% -10%, #17407f 0%, rgba(23,64,127,0) 60%), radial-gradient(900px 600px at 100% 0%, #0d5e7a 0%, rgba(13,94,122,0) 55%), #070f1f; }
* { box-sizing:border-box; }
.wrap { max-width:1100px; margin:0 auto; padding:16px 16px 80px; }
header { display:flex; align-items:center; gap:12px; margin-bottom:14px; }
header h1 { font-size:1.5rem; margin:0; font-weight:600; letter-spacing:.3px; text-shadow:0 0 18px rgba(92,200,255,.45); }
header .sub { opacity:.65; font-size:.85rem; }
.menu { display:none; background:none; border:0; color:inherit; font-size:1.6rem; cursor:pointer; padding:0 6px; }
.menu.show { display:block; }
nav { display:flex; gap:6px; overflow-x:auto; padding-bottom:4px; margin-bottom:14px; }
nav button { flex:0 0 auto; background:rgba(20,46,92,.5); color:#bcd6ff; border:1px solid rgba(120,180,255,.18); border-radius:999px; padding:8px 16px; cursor:pointer; font-size:.92rem; backdrop-filter:blur(10px); }
nav button.on { color:#fff; background:rgba(40,110,210,.55); border-color:rgba(120,200,255,.6); box-shadow:0 0 16px rgba(80,170,255,.35); }
.grid { display:grid; gap:12px; grid-template-columns:repeat(auto-fit,minmax(290px,1fr)); }
.card { background:rgba(16,38,78,.55); border:1px solid rgba(120,180,255,.18); border-radius:18px; padding:16px; backdrop-filter:blur(14px); box-shadow:0 8px 30px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.06); }
.card h2 { margin:0 0 10px; font-size:1.02rem; font-weight:600; display:flex; align-items:center; gap:8px; }
.card h3 { margin:14px 0 6px; font-size:.82rem; text-transform:uppercase; letter-spacing:1px; opacity:.6; font-weight:500; }
.full { grid-column:1/-1; }
.card.link { cursor:pointer; transition:border-color .15s; }
.card.link:hover { border-color:rgba(120,190,255,.55); }
.card.link h2 { margin:0 0 4px; }
.kv { display:grid; grid-template-columns:repeat(auto-fit,minmax(84px,1fr)); gap:8px; margin:6px 0; }
.kv div { background:rgba(8,20,44,.5); border-radius:12px; padding:8px 10px; }
.kv b { display:block; font-size:1.3rem; font-weight:600; }
.kv span { font-size:.72rem; opacity:.65; }
.pill { display:inline-block; padding:3px 10px; border-radius:999px; font-size:.78rem; background:rgba(90,150,255,.18); border:1px solid rgba(120,180,255,.3); margin:2px 4px 2px 0; }
.pill.on { background:rgba(60,200,140,.2); border-color:rgba(90,230,170,.6); color:#bff5dc; box-shadow:0 0 12px rgba(60,220,150,.25); }
.pill.warn { background:rgba(255,170,60,.18); border-color:rgba(255,190,90,.6); color:#ffe1b0; }
.pill.bad { background:rgba(255,80,90,.2); border-color:rgba(255,110,120,.7); color:#ffd0d4; }
.alerts { margin-bottom:12px; }
.alert { background:rgba(255,70,85,.16); border:1px solid rgba(255,110,120,.65); border-radius:14px; padding:10px 14px; margin-bottom:6px; animation:neon 2.6s ease-in-out infinite; }
@keyframes neon { 0%,100% { box-shadow:0 0 6px rgba(255,80,95,.25); } 50% { box-shadow:0 0 20px rgba(255,80,95,.6); } }
button.btn, .btn { background:rgba(50,120,230,.55); color:#fff; border:1px solid rgba(130,200,255,.5); border-radius:12px; padding:9px 14px; cursor:pointer; font-size:.9rem; }
button.btn:hover { background:rgba(70,150,255,.7); }
button.btn.ghost { background:rgba(20,46,92,.5); border-color:rgba(120,180,255,.25); }
button.btn.danger { background:rgba(210,60,75,.5); border-color:rgba(255,120,130,.5); }
button.btn:disabled { opacity:.45; cursor:default; }
.row { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-top:10px; }
.muted { opacity:.65; font-size:.85rem; }
.empty { opacity:.6; text-align:center; padding:26px 10px; }
.stages { display:flex; gap:4px; margin:10px 0 4px; }
.stages i { flex:1; height:6px; border-radius:3px; background:rgba(120,170,255,.2); }
.stages i.done { background:rgba(80,200,255,.75); }
.stages i.cur { background:#ff8a4d; box-shadow:0 0 10px rgba(255,138,77,.7); }
.ms { display:flex; justify-content:space-between; gap:10px; font-size:.84rem; padding:5px 0; border-bottom:1px dashed rgba(120,180,255,.12); }
.ms.due { color:#ffd9a8; }
.ms.dim { opacity:.4; }
form .f, .f { display:flex; flex-direction:column; gap:4px; margin:8px 0; }
label { font-size:.8rem; opacity:.8; }
input, select, textarea { background:rgba(6,16,36,.7); color:#e8f1ff; border:1px solid rgba(120,180,255,.3); border-radius:10px; padding:9px 10px; font-size:.95rem; font-family:inherit; width:100%; }
input[type=checkbox] { width:auto; transform:scale(1.25); margin-right:8px; }
.chk { display:flex; align-items:center; margin:10px 0; font-size:.92rem; opacity:1; }
.fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:4px 14px; }
.hint { font-size:.72rem; opacity:.5; }
table { width:100%; border-collapse:collapse; font-size:.85rem; }
th, td { text-align:left; padding:6px 8px; border-bottom:1px solid rgba(120,180,255,.12); }
th { opacity:.6; font-weight:500; }
.log div { font-size:.85rem; padding:5px 0; border-bottom:1px dashed rgba(120,180,255,.1); display:flex; gap:10px; }
.log time { opacity:.5; min-width:92px; }
.overlay { position:fixed; inset:0; background:rgba(2,8,20,.7); backdrop-filter:blur(4px); display:flex; align-items:center; justify-content:center; z-index:50; padding:12px; }
.modal { background:rgba(14,32,68,.96); border:1px solid rgba(120,190,255,.4); border-radius:20px; padding:18px; width:min(520px,100%); max-height:92vh; overflow:auto; box-shadow:0 0 40px rgba(60,140,255,.25); }
.modal h2 { margin:0 0 6px; }
.chat { display:flex; flex-direction:column; gap:10px; margin:6px 0 12px; max-height:52vh; overflow:auto; }
.msg { max-width:88%; padding:10px 13px; border-radius:16px; line-height:1.4; font-size:.93rem; }
.msg.user { align-self:flex-end; background:rgba(50,120,230,.5); border:1px solid rgba(130,200,255,.4); }
.msg.model { align-self:flex-start; background:rgba(10,26,56,.7); border:1px solid rgba(120,180,255,.2); }
.chips { display:flex; gap:6px; flex-wrap:wrap; margin:6px 0; }
.chip { background:rgba(20,46,92,.6); border:1px solid rgba(120,180,255,.3); border-radius:999px; padding:5px 12px; font-size:.8rem; cursor:pointer; color:#cfe3ff; }
.toast { position:fixed; left:50%; bottom:24px; transform:translateX(-50%); background:rgba(20,50,100,.95); border:1px solid rgba(130,200,255,.5); padding:10px 18px; border-radius:14px; z-index:60; max-width:90vw; }
.toast.err { background:rgba(120,25,40,.95); border-color:rgba(255,120,130,.7); }
.bar { height:8px; border-radius:4px; background:rgba(120,170,255,.2); overflow:hidden; margin:8px 0; }
.bar i { display:block; height:100%; background:linear-gradient(90deg,#3bb0ff,#5ce6c2); }
.trayg { margin:10px 0 4px; }
.trow { display:flex; align-items:center; gap:6px; margin:3px 0; }
.trow > .hd { width:18px; flex:0 0 18px; font-size:.72rem; opacity:.55; text-align:center; }
.cups { flex:1; display:grid; grid-template-columns:repeat(var(--n),minmax(0,1fr)); gap:5px; justify-items:center; }
.cups .hd { width:auto; font-size:.7rem; opacity:.55; }
.cupb { background:none; border:0; padding:0; width:100%; max-width:56px; cursor:pointer; display:block; font-family:inherit; }
.cupb svg { width:100%; height:auto; display:block; overflow:visible; }
.cupb.sel svg { filter:drop-shadow(0 0 5px rgba(92,230,194,.95)); }
.cupb:disabled { opacity:.5; cursor:default; }
.door { text-align:center; font-size:.72rem; opacity:.75; margin-top:8px; padding-top:4px; border-top:3px solid rgba(255,138,77,.7); }
.tent { display:flex; gap:16px; justify-content:center; flex-wrap:wrap; padding:14px 10px; border:2px solid rgba(120,180,255,.3); border-radius:12px; background:rgba(8,20,44,.35); }
.mtray { text-align:center; }
.mrows { display:inline-block; padding:6px; border-radius:8px; background:rgba(60,70,100,.5); border:1px solid rgba(120,180,255,.25); }
.mrow { display:flex; gap:3px; margin:3px 0; }
.mini { display:block; width:11px; height:11px; border-radius:2px 2px 5px 5px; border:1.5px dashed rgba(120,180,255,.4); }
.mini[style] { border-style:solid; }
.mini.lost { opacity:.4; }
.mname { font-size:.72rem; opacity:.7; margin-top:4px; }
.dot { display:inline-block; width:10px; height:10px; border-radius:50%; border:2px solid; vertical-align:middle; }
.sk { padding:10px 0; border-bottom:1px dashed rgba(120,180,255,.15); }
.sk:last-child { border-bottom:0; }
`;

class PepperFarmPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._state = null;
    this._tab = "overview";
    this._modal = null;
    this._busy = false;
    this._photo = null;
    this._chatBatch = "";
    this._draft = "";
    this._toast = null;
    this._narrow = false;
    this.shadowRoot.addEventListener("click", (e) => this._onClick(e));
    this.shadowRoot.addEventListener("input", (e) => {
      if (e.target.id === "ask-text") this._draft = e.target.value;
    });
    this.shadowRoot.addEventListener("change", (e) => this._onChange(e));
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
  }
  set narrow(value) { this._narrow = !!value; if (this._state) this._render(); }
  set panel(_) {}
  set route(_) {}

  connectedCallback() {
    this._timer = setInterval(() => {
      if (!this._hass || this._modal || this._busy) return;
      const active = this.shadowRoot.activeElement;
      if (active && ["INPUT", "SELECT", "TEXTAREA"].includes(active.tagName)) return;
      this._load(true);
    }, 30000);
  }
  disconnectedCallback() { clearInterval(this._timer); }

  async _ws(type, payload = {}) {
    return this._hass.callWS({ type: `pepper_farm/${type}`, ...payload });
  }
  async _load(silent = false) {
    try {
      this._state = await this._ws("state");
      this._render();
    } catch (err) {
      if (!silent) this._showToast(err.message || "Impossibile leggere Pepper Farm", true);
    }
  }
  async _call(type, payload, okMessage) {
    this._busy = true;
    try {
      const result = await this._ws(type, payload);
      if (result && result.batches) this._state = result;
      if (okMessage) this._showToast(okMessage);
      this._busy = false;
      this._render();
      return result;
    } catch (err) {
      this._busy = false;
      this._showToast(err.message || "Errore", true);
      this._render();
      return null;
    }
  }
  _showToast(text, error = false) {
    this._toast = { text, error };
    this._render();
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => { this._toast = null; this._render(); }, error ? 6000 : 2800);
  }

  // ------------------------------------------------------------ eventi
  _onChange(e) {
    if (e.target.id === "photo-input" && e.target.files[0]) this._pickPhoto(e.target.files[0]);
    if (e.target.id === "chat-batch") this._chatBatch = e.target.value;
    if (e.target.id === "sw-soak" && this._modal && this._modal.type === "sow") {
      this._readSow();
      const k = this._state.sowing.soaks.find((x) => x.id === this._modal.sow.soak_id);
      if (k) { this._modal.sow.name = k.name; this._modal.sow.species = k.species; }
      this._render();
    }
    if (e.target.id === "sw-tray" && this._modal && this._modal.type === "sow") {
      this._readSow();
      this._modal.sow.cells = [];
      this._render();
    }
  }
  async _pickPhoto(file) {
    try {
      this._photo = await photoToJpegBase64(file);
      this._render();
    } catch (err) {
      this._showToast("Non riesco a leggere la foto", true);
    }
  }
  _field(id) { return this.shadowRoot.getElementById(id); }

  async _onClick(e) {
    const el = e.target.closest("[data-act]");
    if (!el) return;
    const act = el.dataset.act;
    const id = el.dataset.id;
    const s = this._state;
    switch (act) {
      case "menu": this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true })); break;
      case "tab": this._tab = el.dataset.tab; this._render(); break;
      case "refresh": this._load(); break;
      case "batch-new": this._modal = { type: "batch", batch: { stage: "germination", species: "annuum", qty: 4, sown_on: new Date().toISOString().slice(0, 10) } }; this._render(); break;
      case "batch-edit": this._modal = { type: "batch", batch: { ...s.batches.find((b) => b.id === id) } }; this._render(); break;
      case "modal-close": this._modal = null; this._render(); break;
      case "gh-settings": this._modal = { type: "settings", scope: "greenhouse" }; this._render(); break;
      case "batch-save": await this._saveBatch(); break;
      case "batch-delete":
        if (confirm("Eliminare questo gruppo di piante?")) { this._modal = null; await this._call("batch_delete", { batch_id: id }, "Piante eliminate"); }
        break;
      case "batch-next": {
        const b = s.batches.find((x) => x.id === id);
        const next = STAGE_ORDER[STAGE_ORDER.indexOf(b.stage) + 1];
        if (next && confirm(`Portare "${b.name}" a: ${s.stage_labels[next]}?`)) await this._call("batch_stage", { batch_id: id, stage: next }, `${b.name}: ${s.stage_labels[next]}`);
        break;
      }
      case "batch-fed": {
        const b = s.batches.find((x) => x.id === id);
        await this._call("batch_fed", { batch_id: id }, `${b ? b.name : "Piante"}: concimazione registrata`);
        break;
      }
      case "variety": await this._variety(); break;
      case "save-settings": await this._saveSettings(el.dataset.scope); break;
      case "toggle": await this._call("settings_save", { settings: { [el.dataset.sec]: { [el.dataset.key]: el.checked ?? !s.settings[el.dataset.sec][el.dataset.key] } } }); break;
      case "water-start": {
        const m = parseFloat(this._field("water-min").value) || s.settings.irrigation.minutes;
        await this._call("water", { action: "start", minutes: m }, `Irrigazione avviata (${m} min)`);
        break;
      }
      case "water-stop": await this._call("water", { action: "stop" }, "Valvola chiusa"); break;
      case "photo": this._field("photo-input").click(); break;
      case "photo-clear": this._photo = null; this._render(); break;
      case "chip": this._draft = el.dataset.text; this._render(); break;
      case "ask": await this._ask(); break;
      case "chat-clear":
        if (confirm("Cancellare la conversazione?")) { const r = await this._call("chat_clear", {}); if (r) this._state.chat = []; this._render(); }
        break;
      case "soak-new": this._modal = { type: "soak", soak: { species: "annuum", seeds: 4, started_at: this._localNow() } }; this._render(); break;
      case "soak-edit": this._modal = { type: "soak", soak: { ...s.sowing.soaks.find((k) => k.id === id) } }; this._render(); break;
      case "soak-save": await this._saveSoak(); break;
      case "soak-delete":
        if (confirm("Eliminare questo ammollo?")) { this._modal = null; await this._call("soak_delete", { soak_id: id }, "Ammollo eliminato"); }
        break;
      case "tray-new": this._modal = { type: "tray", tray: { name: "", row_counts: [6, 6, 6], front_first: false } }; this._render(); break;
      case "tray-edit": { const t = s.sowing.trays.find((x) => x.id === id); this._modal = { type: "tray", tray: { id: t.id, name: t.name, row_counts: [...t.row_counts], front_first: t.front_first } }; this._render(); break; }
      case "tray-row-add": { this._readTray(); const c = this._modal.tray.row_counts; c.push(c[c.length - 1] || 5); this._render(); break; }
      case "tray-row-del": { this._readTray(); this._modal.tray.row_counts.pop(); this._render(); break; }
      case "tray-fill": { this._readTray(); const c = this._modal.tray.row_counts; this._modal.tray.row_counts = c.map(() => c[0]); this._render(); break; }
      case "tray-move": await this._call("tray_move", { tray_id: id, direction: el.dataset.dir }, "Vaschetta spostata"); break;
      case "tray-save": await this._saveTray(); break;
      case "tray-delete":
        if (confirm("Eliminare questa vaschetta? Le piante restano nell'elenco, si perde solo la mappa dei bicchierini.")) { this._modal = null; await this._call("tray_delete", { tray_id: id }, "Vaschetta eliminata"); }
        break;
      case "sow-open": this._openSow(el.dataset.soak || "", "", undefined, undefined); break;
      case "sow-cell": this._toggleCell(el.dataset.r, el.dataset.c); break;
      case "sow-save": await this._saveSow(); break;
      case "cell-open": {
        const tray = s.sowing.trays.find((t) => t.id === el.dataset.tray);
        const r = Number(el.dataset.r), c = Number(el.dataset.c);
        if (tray && tray.cells[`${r}:${c}`]) { this._modal = { type: "cell", tray_id: tray.id, r, c }; this._render(); }
        else this._openSow("", el.dataset.tray, r, c);
        break;
      }
      case "cell-act": {
        const m = this._modal;
        const result = await this._call("cell_set", { tray_id: m.tray_id, row: m.r, col: m.c, action: el.dataset.action }, el.dataset.action === "clear" ? "Bicchierino libero" : "Segnato");
        if (result) { this._modal = null; this._render(); }
        break;
      }
      default: break;
    }
  }

  // ----------------------------------------------------------- semina: azioni
  _localNow() { return new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16); }

  _openSow(soakId, trayId, r, c) {
    const sw = this._state.sowing;
    if (!sw.trays.length) {
      this._modal = { type: "tray", tray: { name: "", row_counts: [6, 6, 6], front_first: false } };
      this._showToast("Prima crea una vaschetta: è la mappa dei bicchierini", true);
      return;
    }
    const soak = soakId ? sw.soaks.find((k) => k.id === soakId) : null;
    this._modal = { type: "sow", sow: {
      soak_id: soakId || "", name: soak ? soak.name : "", species: soak ? soak.species : "annuum",
      sown_on: new Date().toISOString().slice(0, 10), tray_id: trayId || sw.trays[0].id,
      cells: r !== undefined ? [`${r}:${c}`] : [],
    } };
    this._render();
  }

  _readSow() {
    if (!this._modal || this._modal.type !== "sow") return;
    const w = this._modal.sow;
    for (const [key, id] of [["soak_id", "sw-soak"], ["name", "sw-name"], ["species", "sw-species"], ["sown_on", "sw-date"], ["tray_id", "sw-tray"]]) {
      const f = this._field(id);
      if (f) w[key] = f.value;
    }
  }

  _toggleCell(r, c) {
    this._readSow();
    const cells = this._modal.sow.cells;
    const key = `${r}:${c}`;
    const i = cells.indexOf(key);
    if (i >= 0) cells.splice(i, 1); else cells.push(key);
    this._render();
  }

  async _saveSow() {
    this._readSow();
    const w = this._modal.sow;
    const sowing = { tray_id: w.tray_id, name: w.name, species: w.species, sown_on: w.sown_on, cells: w.cells.map((k) => k.split(":").map(Number)) };
    if (w.soak_id) sowing.soak_id = w.soak_id;
    const n = w.cells.length;
    const result = await this._call("sow", { sowing }, `Seminati ${n} bicchierini`);
    if (result) { this._modal = null; this._tab = "sowing"; this._render(); }
  }

  async _saveSoak() {
    const g = (id) => this._field(id).value;
    const soak = { id: this._modal.soak.id, name: g("s-name"), species: g("s-species"), seeds: parseInt(g("s-seeds"), 10) || 1, started_at: g("s-start"), note: g("s-note") };
    const result = await this._call("soak_save", { soak }, "Ammollo salvato");
    if (result) { this._modal = null; this._render(); }
  }

  _readTray() {
    if (!this._modal || this._modal.type !== "tray") return;
    const t = this._modal.tray;
    const name = this._field("t-name");
    if (name) t.name = name.value;
    const front = this._field("t-front");
    if (front) t.front_first = front.checked;
    t.row_counts = t.row_counts.map((n, i) => {
      const f = this._field(`t-row-${i}`);
      return f ? parseInt(f.value, 10) || 1 : n;
    });
  }

  async _saveTray() {
    this._readTray();
    const t = this._modal.tray;
    const result = await this._call("tray_save", { tray: { id: t.id, name: t.name, row_counts: t.row_counts, front_first: !!t.front_first } }, "Vaschetta salvata");
    if (result) { this._modal = null; this._render(); }
  }

  async _saveBatch() {
    const g = (id) => this._field(id).value;
    const batch = {
      id: this._modal.batch.id, name: g("b-name"), species: g("b-species"), qty: parseInt(g("b-qty"), 10) || 1,
      sown_on: g("b-sown"), stage: g("b-stage"), notes: g("b-notes"),
      pot_l: parseFloat(g("b-pot")) || 0, in_ground: this._field("b-ground").checked, fed_on: g("b-fed"),
    };
    const result = await this._call("batch_save", { batch }, "Piante salvate");
    if (result) { this._modal = null; this._render(); }
  }

  async _variety() {
    const name = this._field("b-name").value.trim();
    if (!name) { this._showToast("Scrivi prima il nome della varietà", true); return; }
    this._field("b-variety-btn").disabled = true;
    try {
      const info = await this._ws("variety", { name });
      const draft = { ...this._modal.batch, name,
        species: info.species || this._field("b-species").value, qty: this._field("b-qty").value,
        sown_on: this._field("b-sown").value, stage: this._field("b-stage").value,
        pot_l: this._field("b-pot").value, in_ground: this._field("b-ground").checked, fed_on: this._field("b-fed").value };
      const extra = [];
      if (info.scoville_min && info.scoville_max) extra.push(`Scoville ${info.scoville_min.toLocaleString("it-IT")}–${info.scoville_max.toLocaleString("it-IT")}`);
      if (info.notes) extra.push(info.notes);
      draft.notes = [this._field("b-notes").value, ...extra].filter(Boolean).join(" · ");
      this._modal = { type: "batch", batch: draft };
      this._render();
    } catch (err) {
      this._showToast(err.message || "Gemini non risponde", true);
      this._field("b-variety-btn").disabled = false;
    }
  }

  async _saveSettings(scope) {
    const fields = { greenhouse: [...GH_FIELDS, ...HUMID_FIELDS, ...HEATER_FIELDS, ...NOTE_FIELDS], irrigation: [...IRR_FIELDS, ...CAL_FIELDS], fertilizer: FERT_FIELDS }[scope];
    const settings = {};
    for (const [sec, key, , type, , opt] of fields) {
      const input = this._field(`f-${sec}-${key}`);
      if (!input) continue;
      let value;
      if (type === "checkbox") value = input.checked;
      else if (type === "number") value = input.value === "" ? (opt && opt.nullable ? null : undefined) : parseFloat(input.value);
      else if (key === "times") value = input.value.split(",").map((t) => t.trim()).filter(Boolean);
      else value = input.value;
      if (value === undefined) continue;
      (settings[sec] ||= {})[key] = value;
    }
    const result = await this._call("settings_save", { settings }, "Impostazioni salvate");
    if (result && this._modal && this._modal.type === "settings") { this._modal = null; this._render(); }
  }

  async _ask() {
    const question = (this._field("ask-text").value || "").trim();
    if (!question && !this._photo) return;
    const pending = { question };
    if (this._photo) pending.image = this._photo;
    if (this._chatBatch) pending.batch_id = this._chatBatch;
    this._state.chat.push({ role: "user", text: question || "(foto)", photo: !!this._photo });
    this._state.chat.push({ role: "model", text: "Sto pensando…", pending: true });
    this._draft = ""; this._photo = null; this._busy = true; this._render();
    try {
      const r = await this._ws("ask", pending);
      this._state.chat = r.chat;
    } catch (err) {
      this._state.chat = this._state.chat.filter((m) => !m.pending);
      this._showToast(err.message || "Gemini non risponde", true);
    }
    this._busy = false;
    this._render();
    const box = this.shadowRoot.querySelector(".chat"); if (box) box.scrollTop = box.scrollHeight;
  }

  // ----------------------------------------------------------- disegno
  _render() {
    const s = this._state;
    const body = !s ? `<div class="empty">Carico Pepper Farm…</div>` : this._view();
    this.shadowRoot.innerHTML = `<style>${CSS}</style>
      <div class="wrap">
        <header>
          <button class="menu ${this._narrow ? "show" : ""}" data-act="menu" aria-label="Menu">☰</button>
          <div><h1>🌶️ Pepper Farm</h1><div class="sub">Serra, giardino e piante</div></div>
          <div style="flex:1"></div>
          <button class="btn ghost" data-act="refresh">Aggiorna</button>
        </header>
        <nav>${[["overview", "Panoramica"], ["plants", "Piante"], ["sowing", "Semina"], ["greenhouse", "Serra"], ["garden", "Giardino"], ["advisor", "Consulente"]]
          .map(([k, l]) => `<button data-act="tab" data-tab="${k}" class="${this._tab === k ? "on" : ""}">${l}</button>`).join("")}</nav>
        ${body}
      </div>
      ${this._modal ? this._modalHtml() : ""}
      ${this._toast ? `<div class="toast ${this._toast.error ? "err" : ""}">${esc(this._toast.text)}</div>` : ""}`;
    const box = this.shadowRoot.querySelector(".chat");
    if (box) box.scrollTop = box.scrollHeight;
  }

  _view() {
    return { overview: () => this._overview(), plants: () => this._plants(), sowing: () => this._sowing(), greenhouse: () => this._greenhouse(),
      garden: () => this._garden(), advisor: () => this._advisor() }[this._tab]();
  }

  _alertsHtml() {
    const a = this._state.alerts;
    return a.length ? `<div class="alerts">${a.map((x) => `<div class="alert">⚠️ ${esc(x.message)}</div>`).join("")}</div>` : "";
  }

  _vpdClass(vpd, p) {
    if (vpd === null || vpd === undefined || !p) return "";
    return vpd < p.vpd_min - 0.15 || vpd > p.vpd_max + 0.25 ? "warn" : "on";
  }

  _overview() {
    const s = this._state, r = s.readings, gh = s.greenhouse, irr = s.irrigation, d = s.demand;
    const ev = s.events.slice(0, 8).map((e) => `<div><time>${dayTimeIt(e.t)}</time><span>${esc(e.msg)}</span></div>`).join("");
    const next = s.next_milestone;
    return `${this._alertsHtml()}
    <div class="grid">
      <div class="card"><h2>🌡️ Serra</h2>
        <div class="kv"><div><b>${fmt(r.air_c)}°</b><span>Aria</span></div><div><b>${fmt(r.rh, 0)}%</b><span>Umidità</span></div>
          <div><b>${fmt(r.vpd, 2)}</b><span>VPD kPa</span></div><div><b>${fmt(r.substrate_c)}°</b><span>Substrato</span></div></div>
        <div>${this._pill("Lampada", gh.lamp_on, s.configured.lamp)}${this._pill("Tappetini", gh.mats_on, s.configured.mats)}${s.configured.humidifier ? this._pill("Umidificatore", gh.humidifier_on, true) : ""}${s.configured.heater ? this._pill("Riscaldatore", gh.heater_on, true) : ""}
          <span class="pill ${this._vpdClass(r.vpd, s.profile)}">${d.active ? esc(s.stage_labels[d.stage]) : "Serra vuota"}</span></div>
        <div class="muted" style="margin-top:8px">${d.heat ? `Obiettivo substrato ${fmt(d.substrate_c, 0)} °C · ` : ""}Luce ${fmt(d.light_hours, 0)} h</div>
      </div>
      <div class="card"><h2>💧 Giardino</h2>
        <div class="kv"><div><b>${fmt(r.soil_out, 0)}%</b><span>Terreno</span></div><div><b>${fmt(r.outdoor_c)}°</b><span>Esterno</span></div>
          <div><b>${fmt(r.rain_24h, 1)}</b><span>Pioggia mm</span></div></div>
        <div>${irr.run ? `<span class="pill on">Irriga fino alle ${timeIt(irr.run.until)}</span>` : `<span class="pill">${irr.valve_on === null ? "Valvola non collegata" : "Valvola chiusa"}</span>`}</div>
        <div class="muted" style="margin-top:8px">Prossima: ${irr.next ? dayTimeIt(irr.next) : "–"}<br>Ultima decisione: ${esc(DECISION[(irr.last_decision || {}).reason] || "–")}</div>
      </div>
      <div class="card"><h2>🌱 Piante</h2>
        <div class="kv"><div><b>${s.batches.reduce((n, b) => n + (b.qty || 0), 0)}</b><span>Piante</span></div><div><b>${s.batches.length}</b><span>Gruppi</span></div></div>
        ${this._soakPills()}
        ${next ? `<div class="muted">Prossimo: <b>${esc(next.batch)}</b> – ${esc(next.label)} (${dateIt(next.date)})</div>` : `<div class="muted">Nessuna tappa in programma</div>`}
        ${s.fertilizer.due.length ? `<div style="margin-top:8px"><span class="pill warn">🧪 Da concimare: ${s.fertilizer.due.map((x) => esc(x.name)).join(", ")}</span></div>` : s.fertilizer.next ? `<div class="muted" style="margin-top:6px">Prossima concimazione: ${dateIt(s.fertilizer.next)}</div>` : ""}
      </div>
      <div class="card full"><h2>🕑 Ultimi eventi</h2><div class="log">${ev || `<div class="muted">Ancora niente</div>`}</div></div>
    </div>`;
  }

  _pill(label, on, configured) {
    if (!configured) return `<span class="pill">${label}: non collegata</span>`;
    return `<span class="pill ${on ? "on" : ""}">${label} ${on === null ? "?" : on ? "accesa" : "spenta"}</span>`;
  }

  _plants() {
    const s = this._state;
    const cards = s.batches.map((b) => {
      const idx = STAGE_ORDER.indexOf(b.stage);
      const dots = STAGE_ORDER.slice(0, 6).map((_, i) => `<i class="${i < idx ? "done" : i === idx ? "cur" : ""}"></i>`).join("");
      const next = STAGE_ORDER[idx + 1];
      const ms = b.milestones.map((m) => {
        const applies = this._msApplies(m, b);
        return `<div class="ms ${m.due && applies ? "due" : ""} ${applies ? "" : "dim"}"><span>${esc(m.label)}</span><span>${dateIt(m.date)}</span></div>`;
      }).join("");
      const f = b.fert || {}, pot = b.pot || {};
      const hard = b.hardening ? `<h3>Indurimento</h3><div><span class="pill ${b.hardening.done ? "on" : "warn"}">Giorno ${b.hardening.day}: ${esc(b.hardening.phase)}</span></div><div class="muted">${esc(b.hardening.text)}</div>` : "";
      const fert = f.applies ? `<h3>Concimazione</h3>
        <div class="ms ${f.due ? "due" : ""}"><span>${f.due ? "Da fare" : "Prossima"}: ${esc(f.kind)}</span><span>${dateIt(f.next)}</span></div>
        <div class="muted">Ultima: ${f.last ? dateIt(f.last) : "mai registrata"}. ${esc(f.dose)}.</div>` : "";
      const potHtml = `<h3>Vaso</h3><div class="muted">${pot.in_ground ? "In terra" : pot.pot_l ? `Ora: ${fmt(pot.pot_l, 1).replace(/\.0$/, "")} L` : "Vaso non indicato"}${pot.too_small ? ` <span class="pill bad">troppo piccolo</span>` : pot.tight ? ` <span class="pill warn">un po' stretto</span>` : ""}</div>
        ${pot.now ? `<div class="muted">Consigliato ora: ${esc(pot.now)}.</div>` : ""}
        <div class="muted">Definitivo: ${pot.final_min_l}–${pot.final_max_l} L (meglio ${pot.final_best_l} o più; sotto ${pot.floor_l} L è troppo poco).</div>`;
      return `<div class="card"><h2>${esc(b.name)} <span class="pill">${b.qty}×</span></h2>
        <div class="muted"><i>${esc(b.species_label)}</i> · semina ${dateIt(b.sown_on)} · ${b.age_days ?? "–"} giorni</div>
        <div class="stages">${dots}</div>
        <div><span class="pill on">${esc(s.stage_labels[b.stage])}</span> <span class="muted">da ${b.stage_days ?? 0} giorni</span></div>
        ${hard}${fert}${potHtml}
        <h3>Tappe indicative</h3>${ms}
        ${b.notes ? `<h3>Note</h3><div class="muted">${esc(b.notes)}</div>` : ""}
        <div class="row">${f.applies ? `<button class="btn" data-act="batch-fed" data-id="${b.id}">Concimato oggi</button>` : ""}${next ? `<button class="btn" data-act="batch-next" data-id="${b.id}">Avanza: ${esc(s.stage_labels[next])}</button>` : ""}
          <button class="btn ghost" data-act="batch-edit" data-id="${b.id}">Modifica</button></div></div>`;
    }).join("");
    return `<div class="row" style="margin:0 0 12px"><button class="btn" data-act="batch-new">+ Aggiungi piante</button></div>
      <div class="grid">${cards || `<div class="card full empty">Nessuna pianta registrata.<br>Aggiungi il primo gruppo di semi e la serra si regola da sola.</div>`}
      <div class="card full"><h2>🧪 Concimazione</h2>
        <div class="muted">Pepper Farm non dosa niente: ti ricorda quando concimare, e tu tocchi «Concimato oggi». Si parte dalla quarta foglia con 1 ml per litro a settimana e si sale piano; se le foglie sono verde molto scuro riduci, se sono giallicce aumenta un poco. Una scossa in più (NPK 20-20-20) al massimo 4–5 volte a stagione. Il terriccio sta bene con pH 6–6,5: l'acqua del rubinetto lo alza col tempo, meglio piovana o distillata (con acqua dura, 2 ml per litro di aceto bianco).</div>
        ${this._fields(FERT_FIELDS)}
        <div class="row"><button class="btn" data-act="save-settings" data-scope="fertilizer">Salva</button></div></div></div>`;
  }

  _msApplies(m, b) {
    const map = { iron_potassium: ["outdoor", "fruiting"], overwinter: ["outdoor", "fruiting"],
      film_check: ["germination"], germ_check: ["germination"], germ_late: ["germination"], repot: ["seedling", "vegetative"],
      harden: ["vegetative"], transplant: ["vegetative", "hardening"], harvest: ["outdoor", "fruiting"] };
    return (m.stages || map[m.key] || []).includes(b.stage);
  }

  _batchModal() {
    const s = this._state, b = this._modal.batch;
    const species = Object.entries(s.species).map(([k, v]) => `<option value="${k}" ${b.species === k ? "selected" : ""}>${esc(v.label)} – ${esc(v.examples)}</option>`).join("");
    const stages = s.stages.map((k) => `<option value="${k}" ${b.stage === k ? "selected" : ""}>${esc(s.stage_labels[k])}</option>`).join("");
    return `<div class="overlay"><div class="modal">
      <h2>${b.id ? "Modifica piante" : "Nuove piante"}</h2>
      <div class="f"><label>Nome / varietà</label><input id="b-name" value="${esc(b.name || "")}" placeholder="Es. Habanero Orange"></div>
      ${s.configured.gemini ? `<button id="b-variety-btn" class="btn ghost" data-act="variety">✨ Compila con Gemini</button>` : ""}
      <div class="f"><label>Specie</label><select id="b-species">${species}</select></div>
      <div class="fields"><div class="f"><label>Quantità</label><input id="b-qty" type="number" min="1" max="500" value="${esc(b.qty ?? 1)}"></div>
        <div class="f"><label>Data di semina</label><input id="b-sown" type="date" value="${esc(b.sown_on || "")}"></div></div>
      <div class="f"><label>Stadio</label><select id="b-stage">${stages}</select></div>
      <div class="fields"><div class="f"><label>Vaso (litri)</label><input id="b-pot" type="number" min="0" max="200" step="0.1" value="${esc(b.pot_l ?? "")}"><span class="hint">${esc(this._potHint(b.species || "annuum"))}</span></div>
        <div class="f"><label>Ultima concimazione</label><input id="b-fed" type="date" value="${esc(b.fed_on || "")}"></div></div>
      <label class="chk"><input id="b-ground" type="checkbox" ${b.in_ground ? "checked" : ""}> Piantate in terra (non in vaso)</label>
      <div class="f"><label>Note</label><textarea id="b-notes" rows="3">${esc(b.notes || "")}</textarea></div>
      <div class="row"><button class="btn" data-act="batch-save">Salva</button><button class="btn ghost" data-act="modal-close">Annulla</button>
        ${b.id ? `<button class="btn danger" data-act="batch-delete" data-id="${b.id}" style="margin-left:auto">Elimina</button>` : ""}</div>
    </div></div>`;
  }

  // ----------------------------------------------------------- semina: disegno
  _modalHtml() {
    const draw = { batch: () => this._batchModal(), soak: () => this._soakModal(), tray: () => this._trayModal(),
      sow: () => this._sowModal(), cell: () => this._cellModal(), settings: () => this._settingsModal() }[this._modal.type];
    return draw ? draw() : "";
  }

  // Impostazioni della serra in una finestra a parte: si apre da «Impostazioni serra».
  _settingsModal() {
    return `<div class="overlay"><div class="modal">
      <h2>⚙️ Impostazioni serra</h2>
      <div class="muted">I valori di partenza vanno bene: cambiali solo se ti serve.</div>
      <h3>Luce, tappetini e sicurezze</h3>${this._fields(GH_FIELDS)}
      <h3>Umidificatore</h3>${this._fields(HUMID_FIELDS)}
      <h3>Riscaldatore dell'aria</h3>${this._fields(HEATER_FIELDS)}
      <h3>Notifiche</h3>${this._fields(NOTE_FIELDS)}
      <div class="row"><button class="btn" data-act="save-settings" data-scope="greenhouse">Salva</button><button class="btn ghost" data-act="modal-close">Chiudi</button></div>
    </div></div>`;
  }

  _hue(name) { let h = 0; for (const ch of String(name || "").toLowerCase()) h = (h * 31 + ch.charCodeAt(0)) % 360; return h; }
  _cupStyle(name) { const h = this._hue(name); return `background:hsla(${h},65%,42%,.55);border-color:hsl(${h},80%,66%)`; }
  _initials(name) { return esc(String(name || "?").trim().slice(0, 2).toUpperCase()); }
  _hours(h) { return h >= 48 ? `${Math.floor(h / 24)} g ${Math.floor(h % 24)} h` : `${Math.floor(h)} h`; }

  _soakPills() {
    const list = ((this._state.sowing || {}).soaks || []).filter((k) => k.phase === "ready" || k.phase === "late");
    return list.length ? `<div style="margin-top:8px">${list.map((k) => `<span class="pill ${k.phase === "late" ? "warn" : "on"}">🫖 Ammollo ${esc(k.name)}: ${k.phase === "late" ? "semina oggi" : "pronto"}</span>`).join("")}</div>` : "";
  }

  // Bicchierino disegnato: corpo del colore della varietà, terriccio in alto, germoglio se è nato.
  _cupSvg(cell, tag, selected = false) {
    const path = "M6 13 L10 45 Q10.4 48 13 48 L31 48 Q33.6 48 34 45 L38 13 Z";
    let fill = "rgba(8,20,44,.45)", stroke = "rgba(120,180,255,.45)", dash = ' stroke-dasharray="3 3"';
    let label = `<text x="22" y="34" text-anchor="middle" font-size="10" fill="rgba(200,225,255,.75)">${esc(tag)}</text>`;
    if (selected) {
      fill = "rgba(60,200,140,.5)"; stroke = "#5ce6c2"; dash = "";
      label = `<text x="22" y="37" text-anchor="middle" font-size="19" fill="#fff">✓</text>`;
    }
    if (cell) {
      const h = this._hue(cell.name);
      dash = "";
      fill = cell.state === "lost" ? "rgba(120,130,150,.55)" : `hsla(${h},65%,44%,.9)`;
      stroke = cell.state === "lost" ? "rgba(170,180,200,.7)" : `hsl(${h},80%,68%)`;
      label = cell.state === "lost"
        ? `<text x="22" y="39" text-anchor="middle" font-size="22" fill="#ff7b86">✖</text>`
        : `<text x="22" y="35" text-anchor="middle" font-size="12" font-weight="700" fill="#fff" stroke="rgba(0,0,0,.45)" stroke-width="2.4" paint-order="stroke">${this._initials(cell.name)}</text>`;
    }
    let top = "";
    if (cell && cell.state === "sown") top = `<ellipse cx="22" cy="13" rx="2.4" ry="1.3" fill="#e6d49a"/>`;
    if (cell && cell.state === "germinated") {
      top = `<path d="M22 13 C22 9 22 6 22 3" stroke="#5de38e" stroke-width="2.2" fill="none" stroke-linecap="round"/>` +
        `<ellipse cx="16.5" cy="4" rx="5.5" ry="2.7" transform="rotate(-28 16.5 4)" fill="#5de38e"/>` +
        `<ellipse cx="27.5" cy="4" rx="5.5" ry="2.7" transform="rotate(28 27.5 4)" fill="#7af0a5"/>`;
    }
    const soil = `<ellipse cx="22" cy="13" rx="16" ry="5" fill="#4b3421" stroke="${stroke}" stroke-width="1.5"/>`;
    return `<svg viewBox="0 0 44 50" aria-hidden="true"><path d="${path}" fill="${fill}" stroke="${stroke}" stroke-width="2"${dash}/>${soil}${top}${label}</svg>`;
  }

  // La fila più vicina alla porta sta in basso, come guardando la tenda da davanti.
  _rowOrder(tray) {
    const idx = tray.row_counts.map((_, i) => i);
    return tray.front_first ? idx.reverse() : idx;
  }

  // Ogni fila ha il suo numero di bicchierini (come le mensole di uno scaffale); le colonne vanno da sinistra a destra.
  _trayGrid(tray, pick = null) {
    const letters = this._state.sowing.row_letters;
    const max = Math.max(...tray.row_counts);
    const head = `<div class="trow"><span class="hd"></span><div class="cups" style="--n:${max}">${Array.from({ length: max }, (_, c) => `<span class="hd">${c + 1}</span>`).join("")}</div></div>`;
    const rows = this._rowOrder(tray).map((r) => {
      let cups = "";
      for (let c = 0; c < tray.row_counts[r]; c++) {
        const cell = tray.cells[`${r}:${c}`];
        const tag = `${letters[r] || "?"}${c + 1}`;
        const where = `data-tray="${tray.id}" data-r="${r}" data-c="${c}"`;
        if (cell) {
          cups += `<button class="cupb" ${pick ? "disabled" : `data-act="cell-open" ${where}`} title="${esc(cell.name)} · ${tag}">${this._cupSvg(cell, tag)}</button>`;
        } else if (pick) {
          const sel = pick.has(`${r}:${c}`);
          cups += `<button class="cupb ${sel ? "sel" : ""}" data-act="sow-cell" data-r="${r}" data-c="${c}" aria-label="${tag}">${this._cupSvg(null, tag, sel)}</button>`;
        } else {
          cups += `<button class="cupb" data-act="cell-open" ${where} aria-label="${tag} libero">${this._cupSvg(null, tag)}</button>`;
        }
      }
      return `<div class="trow"><span class="hd">${letters[r] || "?"}</span><div class="cups" style="--n:${max}">${cups}</div></div>`;
    }).join("");
    return `<div class="trayg">${head}${rows}<div class="door">Davanti · porta della tenda</div></div>`;
  }

  // Tutta la tenda dall'alto in miniatura: le vaschette da sinistra a destra, come le vedi entrando.
  _tentMap() {
    const sw = this._state.sowing;
    if (!sw.trays.length) return "";
    const blocks = sw.trays.map((t) => {
      const rows = this._rowOrder(t).map((r) => `<div class="mrow">${Array.from({ length: t.row_counts[r] }, (_, c) => {
        const cell = t.cells[`${r}:${c}`];
        return cell ? `<i class="mini ${cell.state === "lost" ? "lost" : ""}" style="${this._cupStyle(cell.name)}"></i>` : `<i class="mini"></i>`;
      }).join("")}</div>`).join("");
      return `<div class="mtray"><div class="mrows">${rows}</div><div class="mname">${esc(t.name)}</div></div>`;
    }).join("");
    return `<div class="card full"><h2>🏕️ La tenda dall'alto</h2><div class="tent">${blocks}</div><div class="door">Davanti · porta della tenda</div></div>`;
  }

  _legend(tray) {
    const s = this._state;
    const groups = {};
    for (const cell of Object.values(tray.cells)) {
      const g = (groups[cell.name] ||= { sown: 0, germinated: 0, lost: 0, species: cell.species, sown_on: cell.sown_on, batch_id: cell.batch_id });
      g[cell.state] += 1;
    }
    return Object.entries(groups).map(([name, g]) => {
      const total = g.sown + g.germinated + g.lost;
      const batch = s.batches.find((b) => b.id === g.batch_id);
      const all = batch && batch.stage === "germination" && g.sown === 0 && g.germinated > 0;
      const sp = s.species[g.species];
      return `<div class="ms"><span><i class="dot" style="${this._cupStyle(name)}"></i> <b>${esc(name)}</b> <span class="muted">${sp ? esc(sp.label) + " · " : ""}semina ${dateIt(g.sown_on)}</span>
          ${all ? `<br><button class="btn" style="margin-top:6px" data-act="batch-next" data-id="${batch.id}">Tutte nate: passa a ${esc(s.stage_labels.seedling)}</button>` : ""}</span>
        <span>🌱 ${g.germinated}/${total}${g.lost ? ` · ✖ ${g.lost}` : ""}</span></div>`;
    }).join("");
  }

  _soakCard(k) {
    const sw = this._state.sowing, sp = this._state.species[k.species];
    const pill = k.phase === "ready" ? `<span class="pill on">Pronto: puoi seminare</span>`
      : k.phase === "late" ? `<span class="pill warn">Oltre ${sw.soak_hours[1]} ore: semina oggi</span>`
        : `<span class="pill">In ammollo da ${this._hours(k.hours)}</span>`;
    return `<div class="sk"><div><b>${esc(k.name)}</b> <span class="pill">${k.seeds} semi</span> ${pill}</div>
      <div class="muted">${sp ? `<i>${esc(sp.label)}</i> · ` : ""}iniziato ${dayTimeIt(k.started_at)} · pronto da ${dayTimeIt(k.ready_at)} · entro ${dayTimeIt(k.late_at)}${k.note ? ` · ${esc(k.note)}` : ""}</div>
      <div class="bar"><i style="width:${k.progress_pct}%"></i></div>
      <div class="row" style="margin-top:4px"><button class="btn" data-act="sow-open" data-soak="${k.id}">Semina</button>
        <button class="btn ghost" data-act="soak-edit" data-id="${k.id}">Modifica</button></div></div>`;
  }

  _sowing() {
    const s = this._state, sw = s.sowing;
    const active = sw.soaks.filter((k) => k.status === "soaking");
    const done = sw.soaks.filter((k) => k.status !== "soaking");
    const trays = sw.trays.map((t) => {
      const n = Object.keys(t.cells).length;
      const total = t.row_counts.reduce((a, b) => a + b, 0);
      return `<div class="card full"><h2>🥤 ${esc(t.name)} <span class="pill">${n}/${total}</span></h2>
        ${this._trayGrid(t)}
        <div class="muted" style="text-align:center">Tocca un bicchierino libero per seminarlo, uno occupato per segnare «nato» o «non nato»</div>
        ${n ? `<h3>Chi c'è nei bicchierini</h3>${this._legend(t)}` : ""}
        <div class="row"><button class="btn ghost" data-act="tray-edit" data-id="${t.id}">Modifica file e posizione</button></div></div>`;
    }).join("");
    return `<div class="row" style="margin:0 0 12px"><button class="btn" data-act="soak-new">+ Nuovo ammollo</button>
        <button class="btn ghost" data-act="sow-open">Semina senza ammollo</button><button class="btn ghost" data-act="tray-new">+ Vaschetta</button></div>
      <div class="grid">
      <div class="card full"><h2>🫖 Ammollo in camomilla</h2>
        <div class="muted">Infuso di camomilla freddo (2 bustine per tazza), semi dentro per ${sw.soak_hours[0]}–${sw.soak_hours[1]} ore. Serve soprattutto ai chinense, per liberare le foglioline dal tegumento; per gli altri è facoltativo. Quando arrivano a ${sw.soak_hours[0]} ore ti avviso.</div>
        ${active.map((k) => this._soakCard(k)).join("") || `<div class="empty">Nessun ammollo in corso</div>`}
        ${done.length ? `<h3>Già seminati</h3>${done.map((k) => `<div class="ms"><span>${esc(k.name)} · ${k.seeds} semi${k.sown_on ? ` · seminato ${dateIt(k.sown_on)}` : ""}</span><span><button class="btn ghost" data-act="soak-delete" data-id="${k.id}">✕</button></span></div>`).join("")}` : ""}
      </div>
      ${this._tentMap()}
      ${trays || `<div class="card full empty">Nessuna vaschetta.<br>Crea una vaschetta con le file di bicchierini come le vedi dall'alto sul tappetino: ogni fila può avere un numero diverso. Poi segni dove hai seminato ogni varietà.</div>`}
      </div>`;
  }

  _soakModal() {
    const s = this._state, k = this._modal.soak, h = s.sowing.soak_hours;
    const species = Object.entries(s.species).map(([key, v]) => `<option value="${key}" ${k.species === key ? "selected" : ""}>${esc(v.label)} – ${esc(v.examples)}</option>`).join("");
    return `<div class="overlay"><div class="modal">
      <h2>${k.id ? "Modifica ammollo" : "Nuovo ammollo in camomilla"}</h2>
      <div class="muted">Infuso freddo, 2 bustine per tazza. Dopo ${h[0]} ore i semi sono pronti, meglio seminarli entro ${h[1]}.</div>
      <div class="f"><label>Varietà</label><input id="s-name" value="${esc(k.name || "")}" placeholder="Es. Habanero Orange"></div>
      <div class="f"><label>Specie</label><select id="s-species">${species}</select></div>
      <div class="fields"><div class="f"><label>Semi</label><input id="s-seeds" type="number" min="1" max="500" value="${esc(k.seeds ?? 1)}"></div>
        <div class="f"><label>Inizio ammollo</label><input id="s-start" type="datetime-local" value="${esc(String(k.started_at || "").slice(0, 16))}"></div></div>
      <div class="f"><label>Note</label><input id="s-note" value="${esc(k.note || "")}"></div>
      <div class="row"><button class="btn" data-act="soak-save">Salva</button><button class="btn ghost" data-act="modal-close">Annulla</button>
        ${k.id ? `<button class="btn danger" data-act="soak-delete" data-id="${k.id}" style="margin-left:auto">Elimina</button>` : ""}</div>
    </div></div>`;
  }

  _trayModal() {
    const t = this._modal.tray, sw = this._state.sowing;
    const rows = t.row_counts.map((n, i) => `<div class="f" style="flex-direction:row;align-items:center;gap:10px"><label style="width:64px;margin:0">Fila ${sw.row_letters[i] || "?"}</label><input id="t-row-${i}" type="number" min="1" max="${sw.max_cols}" value="${n}" style="width:90px"><span class="muted">bicchierini</span></div>`).join("");
    return `<div class="overlay"><div class="modal">
      <h2>${t.id ? "Modifica vaschetta" : "Nuova vaschetta"}</h2>
      <div class="muted">Come gli scaffali: ogni fila ha il suo numero di bicchierini. Guarda la tenda da davanti, dalla porta: le colonne vanno da sinistra a destra.</div>
      <div class="f"><label>Nome</label><input id="t-name" value="${esc(t.name || "")}" placeholder="Es. Tappetino sinistro"></div>
      ${rows}
      <div class="row"><button class="btn ghost" data-act="tray-row-add" ${t.row_counts.length >= sw.max_rows ? "disabled" : ""}>+ Fila</button>
        <button class="btn ghost" data-act="tray-row-del" ${t.row_counts.length <= 1 ? "disabled" : ""}>− Ultima fila</button>
        <button class="btn ghost" data-act="tray-fill">Tutte come la A</button></div>
      <label class="chk"><input id="t-front" type="checkbox" ${t.front_first ? "checked" : ""}> La fila A è la più vicina alla porta</label>
      ${t.id ? `<div class="row"><button class="btn ghost" data-act="tray-move" data-id="${t.id}" data-dir="left">◀ A sinistra</button><button class="btn ghost" data-act="tray-move" data-id="${t.id}" data-dir="right">A destra ▶</button></div>` : ""}
      <div class="row"><button class="btn" data-act="tray-save">Salva</button><button class="btn ghost" data-act="modal-close">Annulla</button>
        ${t.id ? `<button class="btn danger" data-act="tray-delete" data-id="${t.id}" style="margin-left:auto">Elimina</button>` : ""}</div>
    </div></div>`;
  }

  _sowModal() {
    const s = this._state, sw = s.sowing, w = this._modal.sow;
    const tray = sw.trays.find((t) => t.id === w.tray_id) || sw.trays[0];
    const soaks = [`<option value="">Senza ammollo</option>`].concat(sw.soaks.filter((k) => k.status === "soaking")
      .map((k) => `<option value="${k.id}" ${w.soak_id === k.id ? "selected" : ""}>${esc(k.name)} (${k.seeds} semi)</option>`)).join("");
    const species = Object.entries(s.species).map(([key, v]) => `<option value="${key}" ${w.species === key ? "selected" : ""}>${esc(v.label)} – ${esc(v.examples)}</option>`).join("");
    const trays = sw.trays.map((t) => `<option value="${t.id}" ${t.id === tray.id ? "selected" : ""}>${esc(t.name)}</option>`).join("");
    const picked = w.cells.map((k) => { const [r, c] = k.split(":").map(Number); return `${sw.row_letters[r] || "?"}${c + 1}`; });
    const soak = w.soak_id ? sw.soaks.find((k) => k.id === w.soak_id) : null;
    return `<div class="overlay"><div class="modal">
      <h2>Semina</h2>
      <div class="f"><label>Ammollo</label><select id="sw-soak">${soaks}</select></div>
      <div class="f"><label>Varietà</label><input id="sw-name" value="${esc(w.name || "")}" placeholder="Es. Habanero Orange"></div>
      <div class="fields"><div class="f"><label>Specie</label><select id="sw-species">${species}</select></div>
        <div class="f"><label>Data di semina</label><input id="sw-date" type="date" value="${esc(w.sown_on)}"></div></div>
      <div class="f"><label>Vaschetta</label><select id="sw-tray">${trays}</select></div>
      <div class="muted">Tocca i bicchierini liberi dove hai seminato${soak ? ` (semi in ammollo: ${soak.seeds})` : ""}.</div>
      ${this._trayGrid(tray, new Set(w.cells))}
      <div class="muted" style="text-align:center">${picked.length ? `Scelti ${picked.length}: ${esc(picked.join(", "))}` : "Nessun bicchierino scelto"}</div>
      <div class="row"><button class="btn" data-act="sow-save" ${picked.length ? "" : "disabled"}>Semina ${picked.length || ""}</button><button class="btn ghost" data-act="modal-close">Annulla</button></div>
    </div></div>`;
  }

  _cellModal() {
    const s = this._state, m = this._modal;
    const tray = s.sowing.trays.find((t) => t.id === m.tray_id);
    const cell = tray && tray.cells[`${m.r}:${m.c}`];
    if (!cell) return "";
    const sp = s.species[cell.species];
    const state = { sown: ["Seminato", "pill"], germinated: ["Nato", "pill on"], lost: ["Non nato / perso", "pill bad"] }[cell.state];
    return `<div class="overlay"><div class="modal">
      <h2>${esc(tray.name)} · ${s.sowing.row_letters[m.r] || "?"}${m.c + 1}</h2>
      <div><i class="dot" style="${this._cupStyle(cell.name)}"></i> <b>${esc(cell.name)}</b> <span class="muted">${sp ? esc(sp.label) : ""}</span></div>
      <div style="margin:8px 0"><span class="${state[1]}">${state[0]}</span></div>
      <div class="muted">Seminato il ${dateIt(cell.sown_on)}${cell.germinated_on ? ` · nato il ${dateIt(cell.germinated_on)}` : ""}</div>
      <div class="row">${cell.state !== "germinated" ? `<button class="btn" data-act="cell-act" data-action="germinated">🌱 È nato</button>` : ""}
        ${cell.state !== "lost" ? `<button class="btn ghost" data-act="cell-act" data-action="lost">✖ Non è nato</button>` : ""}
        ${cell.state !== "sown" ? `<button class="btn ghost" data-act="cell-act" data-action="sown">Torna a seminato</button>` : ""}</div>
      <div class="row"><button class="btn danger" data-act="cell-act" data-action="clear">Libera il bicchierino</button><button class="btn ghost" data-act="modal-close" style="margin-left:auto">Chiudi</button></div>
      <div class="hint" style="margin-top:8px">Se togli il bicchierino dal tappetino o lo rinvasi, liberalo: il gruppo di piante resta nell'elenco.</div>
    </div></div>`;
  }

  _potHint(species) {
    const r = (this._state.pot_final || {})[species];
    return r ? `Vaso definitivo per questa specie: ${r[0]}–${r[1]} litri (meglio ${r[2]} o più)` : "";
  }

  _fields(list) {
    const s = this._state;
    return `<div class="fields">${list.map(([sec, key, label, type, hint, opt]) => {
      const v = s.settings[sec][key];
      const id = `f-${sec}-${key}`;
      if (type === "checkbox") return `<label class="chk"><input id="${id}" type="checkbox" ${v ? "checked" : ""}> ${esc(label)}</label>`;
      const attrs = opt ? ["min", "max", "step"].filter((a) => opt[a] !== undefined).map((a) => `${a}="${opt[a]}"`).join(" ") : "";
      const value = Array.isArray(v) ? v.join(", ") : v ?? "";
      return `<div class="f"><label for="${id}">${esc(label)}</label><input id="${id}" type="${type === "number" ? "number" : type}" ${attrs} value="${esc(value)}">${hint ? `<span class="hint">${esc(hint)}</span>` : ""}</div>`;
    }).join("")}</div>`;
  }

  _greenhouse() {
    const s = this._state, d = s.demand, gh = s.greenhouse, r = s.readings;
    const rows = Object.entries(s.stage_profiles).map(([k, p]) => `<tr><td>${esc(s.stage_labels[k])}</td><td>${p.heat ? fmt(p.substrate_c, 0) + " °C" : "–"}</td><td>${p.air_min}–${p.air_max} °C</td><td>${p.rh_min}–${p.rh_max}% <span class="muted">${p.humidify === false ? "(aria della tenda: i semi sono sotto pellicola, circa 90%)" : `(obiettivo ${p.rh_target ?? "–"}%)`}</span></td><td>${p.vpd_min}–${p.vpd_max}</td><td>${p.light_hours} h</td></tr>`).join("");
    return `${this._alertsHtml()}<div class="grid">
      <div class="card"><h2>🌡️ Adesso</h2>
        <div class="kv"><div><b>${fmt(r.air_c)}°</b><span>Aria</span></div><div><b>${fmt(r.rh, 0)}%</b><span>Umidità</span></div><div><b>${fmt(r.vpd, 2)}</b><span>VPD</span></div><div><b>${fmt(r.substrate_c)}°</b><span>Substrato</span></div></div>
        <div>${this._pill("Lampada", gh.lamp_on, s.configured.lamp)} <span class="muted">${esc(LAMP_REASON[gh.lamp_reason] || "")}</span></div>
        <div>${this._pill("Tappetini", gh.mats_on, s.configured.mats)} <span class="muted">${esc(MATS_REASON[gh.mats_reason] || "")}</span></div>
        ${s.configured.humidifier ? `<div>${this._pill("Umidificatore", gh.humidifier_on, true)} <span class="muted">${esc(HUMID_REASON[gh.humid_reason] || "")}</span></div>` : ""}
        ${s.configured.heater ? `<div>${this._pill("Riscaldatore", gh.heater_on, true)} <span class="muted">${esc(HEATER_REASON[gh.heater_reason] || "")}</span></div>` : ""}
        <div class="row"><label class="chk" style="margin:0"><input type="checkbox" data-act="toggle" data-sec="greenhouse" data-key="auto" ${s.settings.greenhouse.auto ? "checked" : ""}> Automazione serra attiva</label></div>
        ${s.configured.humidifier ? `<label class="chk"><input type="checkbox" data-act="toggle" data-sec="greenhouse" data-key="humidifier_auto" ${s.settings.greenhouse.humidifier_auto ? "checked" : ""}> Automazione umidificatore attiva</label>` : `<div class="muted" style="margin-top:8px">Umidificatore non collegato: aggiungilo nelle opzioni dell'integrazione.</div>`}
        ${s.configured.heater ? `<label class="chk"><input type="checkbox" data-act="toggle" data-sec="greenhouse" data-key="heater_auto" ${s.settings.greenhouse.heater_auto ? "checked" : ""}> Automazione riscaldatore attiva</label>` : `<div class="muted" style="margin-top:8px">Riscaldatore dell'aria non collegato: aggiungilo nelle opzioni dell'integrazione.</div>`}
      </div>
      <div class="card"><h2>🎯 Cosa chiede la serra</h2>
        ${d.active ? `<div class="kv"><div><b>${d.heat ? fmt(d.substrate_c, 0) + "°" : "–"}</b><span>Substrato</span></div><div><b>${d.heater_c != null ? fmt(d.heater_c, 0) + "°" : "–"}</b><span>Aria minima</span></div><div><b>${fmt(d.light_hours, 0)} h</b><span>Luce</span></div><div><b>${d.light_pct || "–"}${d.light_pct ? "%" : ""}</b><span>Manopola</span></div></div>
          <div class="muted">Stadio più giovane: <b>${esc(s.stage_labels[d.stage])}</b>${d.light_hours > 0 ? ` · lampada a ${esc(d.lamp_cm)} cm dalle piante` : " · ancora al buio"}.${d.light_hours > 0 ? "<br>La manopola della lampada è manuale: regolala a mano quando cambia lo stadio." : ""}${d.humidify === false ? "<br>In germinazione l'umidità alta serve sotto la pellicola, non nella tenda: l'umidificatore resta fermo." : ""}</div>`
          : `<div class="muted">Nessuna pianta in serra: lampada e tappetini restano spenti.</div>`}
      </div>
      <div class="card full"><h2>📋 Profili per stadio</h2><div style="overflow:auto"><table><tr><th>Stadio</th><th>Substrato</th><th>Aria</th><th>Umidità</th><th>VPD kPa</th><th>Luce</th></tr>${rows}</table></div></div>
      <div class="card full link" data-act="gh-settings" role="button" tabindex="0"><h2>⚙️ Impostazioni serra <span class="muted" style="float:right">›</span></h2>
        <div class="muted">Luce e tappetini, sicurezze, umidificatore, riscaldatore, notifiche</div></div>
    </div>`;
  }

  _garden() {
    const s = this._state, irr = s.irrigation;
    let remaining = "";
    if (irr.run) {
      const total = (new Date(irr.run.until) - new Date(irr.run.started)) / 1000;
      const left = Math.max(0, (new Date(irr.run.until) - new Date()) / 1000);
      remaining = `<div class="bar"><i style="width:${Math.min(100, Math.max(0, 100 - (left / total) * 100))}%"></i></div><div class="muted">Restano circa ${Math.ceil(left / 60)} min (${esc(RUN_REASON[irr.run.reason] || irr.run.reason)})</div>`;
    }
    const hist = s.history.map((h) => `<tr><td>${dayTimeIt(h.start)}</td><td>${h.actual} / ${h.planned} min</td><td>${esc(RUN_REASON[h.reason] || h.reason)}</td></tr>`).join("");
    return `${this._alertsHtml()}<div class="grid">
      <div class="card"><h2>💧 Irrigazione</h2>
        ${s.configured.valve ? "" : `<div class="muted">Nessuna valvola collegata: aggiungila nelle opzioni dell'integrazione.</div>`}
        <div>${irr.run ? `<span class="pill on">In corso fino alle ${timeIt(irr.run.until)}</span>` : `<span class="pill">Valvola chiusa</span>`}</div>${remaining}
        <div class="muted" style="margin-top:8px">Prossima: ${irr.next ? dayTimeIt(irr.next) : "–"}<br>Ultima decisione: ${esc(DECISION[(irr.last_decision || {}).reason] || "–")}</div>
        <div class="row"><input id="water-min" type="number" min="1" max="120" style="width:90px" value="${s.settings.irrigation.minutes}"><span class="muted">min</span>
          <button class="btn" data-act="water-start" ${s.configured.valve && !irr.run ? "" : "disabled"}>Irriga ora</button>
          <button class="btn danger" data-act="water-stop" ${irr.run ? "" : "disabled"}>Ferma</button></div>
        <label class="chk"><input type="checkbox" data-act="toggle" data-sec="irrigation" data-key="auto" ${s.settings.irrigation.auto ? "checked" : ""}> Automazione irrigazione</label>
        <label class="chk"><input type="checkbox" data-act="toggle" data-sec="irrigation" data-key="paused" ${s.settings.irrigation.paused ? "checked" : ""}> In pausa (nessuna irrigazione automatica)</label>
      </div>
      <div class="card"><h2>🕑 Ultime irrigazioni</h2>${hist ? `<table><tr><th>Quando</th><th>Durata</th><th>Motivo</th></tr>${hist}</table>` : `<div class="muted">Nessuna irrigazione registrata</div>`}</div>
      <div class="card full"><h2>⚙️ Programma e regole</h2>${this._fields(IRR_FIELDS)}<h3>Calendario e meteo</h3>${this._fields(CAL_FIELDS)}
        <div class="row"><button class="btn" data-act="save-settings" data-scope="irrigation">Salva</button></div>
        <div class="hint" style="margin-top:8px">L'irrigazione parte solo se c'è almeno un gruppo di piante in stadio "In giardino" o "Fruttificazione".</div></div>
    </div>`;
  }

  _advisor() {
    const s = this._state;
    if (!s.configured.gemini) return `<div class="card empty">Per usare il consulente aggiungi la chiave API di Gemini nelle opzioni dell'integrazione (Impostazioni → Dispositivi e servizi → Pepper Farm → Configura).</div>`;
    const chat = s.chat.map((m) => `<div class="msg ${m.role}">${m.photo ? "📷 " : ""}${rich(m.text)}</div>`).join("");
    const batches = [`<option value="">Tutte le piante</option>`].concat(s.batches.map((b) => `<option value="${b.id}" ${this._chatBatch === b.id ? "selected" : ""}>${esc(b.name)}</option>`)).join("");
    const chips = ["Come sta la mia serra adesso?", "Le foglie ingialliscono: cause probabili?", "Quando conviene trapiantare in giardino?", "Come aumento la resa dei fiori?"]
      .map((t) => `<span class="chip" data-act="chip" data-text="${esc(t)}">${esc(t)}</span>`).join("");
    return `<div class="card"><h2>✨ Consulente Gemini</h2>
      <div class="chat">${chat || `<div class="muted">Fai una domanda o allega una foto della pianta: il consulente conosce piante, serra e misure di adesso.</div>`}</div>
      <div class="chips">${chips}</div>
      <div class="f"><label>Riguarda</label><select id="chat-batch">${batches}</select></div>
      <div class="f"><textarea id="ask-text" rows="3" placeholder="Scrivi la domanda…">${esc(this._draft)}</textarea></div>
      ${this._photo ? `<div class="pill on">📷 Foto allegata <span data-act="photo-clear" style="cursor:pointer">✕</span></div>` : ""}
      <input id="photo-input" type="file" accept="image/*" hidden>
      <div class="row"><button class="btn" data-act="ask" ${this._busy ? "disabled" : ""}>Chiedi</button>
        <button class="btn ghost" data-act="photo">📷 Foto</button>
        <button class="btn ghost" data-act="chat-clear" style="margin-left:auto">Pulisci</button></div>
    </div>`;
  }
}

customElements.define("pepper-farm-panel", PepperFarmPanel);
