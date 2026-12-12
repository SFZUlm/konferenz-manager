/* Konferenz-Manager Karte – Countdown, Verzug und Zeitverlauf je Raum */
const CARD_TAG = "konferenz-manager-card";
const DOMAIN = "konferenz_manager";
const RING_R = 112;
const RING_C = 2 * Math.PI * RING_R;
const PLAN_R = 94;
const PLAN_C = 2 * Math.PI * PLAN_R;
const EARLY_WARN_DEFAULT_S = 600; // Prognose >10 min vor Plan -> Warnung
const DELAY_TOLERANCE_S = 30; // darunter gilt "im Plan"
const LOGO_URL = "/konferenz_manager/dispektrum-logo.png";

const ICONS = {
  play: '<path d="M8 5.1v13.8L19 12z" fill="currentColor"/>',
  pause: '<path d="M14 19h4V5h-4zM6 19h4V5H6z" fill="currentColor"/>',
  stop: '<path d="M7 7h10v10H7z" fill="currentColor"/>',
  next: '<path d="M16 18h2V6h-2zM6 18l8.5-6L6 6z" fill="currentColor"/>',
  prev: '<path d="M6 18V6h2v12zM9.5 12 18 6v12z" fill="currentColor"/>',
  reset:
    '<path d="M5 12a7 7 0 1 0 2.2-5.1" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M4.5 3.5v4.8h4.8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
  restart:
    '<path d="M5 12a7 7 0 1 0 2.2-5.1" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M4.5 3.5v4.8h4.8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M10.5 9.5v5l4-2.5z" fill="currentColor"/>',
  upload:
    '<path d="M12 16V5m0 0-4 4m4-4 4 4M5 19h14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
  monitor:
    '<rect x="3" y="4" width="18" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M8 20h8M12 16v4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  phone:
    '<rect x="7" y="2.5" width="10" height="19" rx="2.5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="18" r="1.1" fill="currentColor"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2" fill="currentColor"/><path d="M8 11V8a4 4 0 0 1 8 0v3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  unlock:
    '<rect x="5" y="11" width="14" height="9" rx="2" fill="currentColor"/><path d="M8 11V8a4 4 0 0 1 7.6-1.8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
};
const icon = (name, size = 20) =>
  `<svg viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true">${ICONS[name]}</svg>`;

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = (n) => String(n).padStart(2, "0");

function clock(sec) {
  sec = Math.abs(Math.trunc(sec));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return (h ? `${h}:${pad(m)}` : pad(m)) + `:${pad(s)}`;
}

function durText(sec) {
  const m = Math.max(1, Math.round(Math.abs(sec) / 60));
  if (m >= 60) return `${Math.floor(m / 60)} h ${pad(m % 60)} min`;
  return `${m} min`;
}

/** Verzug (s): >0 zu spät (rot), <0 früher (grün). */
function delayInfo(s) {
  if (s == null || Number.isNaN(s)) return null;
  const a = Math.abs(s);
  if (a < DELAY_TOLERANCE_S) return { cls: "ok", text: "im Plan", short: "im Plan" };
  const t = durText(a);
  return s > 0
    ? { cls: "bad", text: `+${t} Verzug`, short: `+${t}` }
    : { cls: "early", text: `−${t} früher`, short: `−${t}` };
}

class KonferenzManagerCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._seen = {};
    this._built = false;
    this._msg = null;
    this._showForm = false;
    this._pw = null;
    this._layout = null;
    try {
      this._layout = localStorage.getItem("km_layout");
    } catch (e) {
      /* ohne Speicher: Auswahl gilt nur bis zum Neuladen */
    }
    if (this._layout !== "pc" && this._layout !== "mobile") {
      // Erstbenutzung: nach Bildschirmbreite vorbelegen, danach zählt die Auswahl des Umschalters
      this._layout = window.matchMedia?.("(max-width: 700px)").matches ? "mobile" : "pc";
    }
    try {
      this._pw = sessionStorage.getItem("km_pw") || null; // gilt nur für diesen Browser-Tab
    } catch (e) {
      /* ohne Speicher: nur im Arbeitsspeicher */
    }
  }

  setConfig(config) {
    this._config = { title: "Konferenz-Manager", show_timeline: true, show_upload: true, timeline_items: 3, show_logo: true, logo_url: LOGO_URL, ...config };
    this._built = false;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._track()) this._render();
  }

  connectedCallback() {
    this._timer = setInterval(() => this._render(), 1000);
  }
  disconnectedCallback() {
    clearInterval(this._timer);
  }

  getCardSize() {
    return 10;
  }
  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }
  static getStubConfig() {
    return { type: `custom:${CARD_TAG}` };
  }

  // ---------------------------------------------------------------- Daten
  _entityIds() {
    if (!this._hass) return [];
    // Feste Entitätenliste nur verwenden, solange sie auch Räume liefert. Nach einem Wechsel der
    // Raumnamen (neue CSV) gelten die alten Entitäten nicht mehr -> automatisch alle Räume suchen.
    if (Array.isArray(this._config?.entities) && this._config.entities.length) {
      const live = this._config.entities.filter((id) => this._hass.states[id]?.attributes?.konferenz_manager_room === true);
      if (live.length) return live;
    }
    return Object.keys(this._hass.states)
      .filter((id) => id.startsWith("sensor.") && this._hass.states[id].attributes?.konferenz_manager_room === true)
      .sort((a, b) => {
        const A = this._hass.states[a].attributes;
        const B = this._hass.states[b].attributes;
        return (A.room_order ?? 0) - (B.room_order ?? 0) || String(A.room).localeCompare(String(B.room), "de");
      });
  }

  /** Merkt sich, wann ein Zustand lokal ankam (Drift ohne Uhren-Abgleich Server/Browser). */
  _track() {
    let changed = false;
    const ids = this._entityIds();
    const key = ids.join("|");
    if (key !== this._idsKey) {
      this._idsKey = key;
      changed = true;
    }
    for (const id of ids) {
      const st = this._hass.states[id];
      if (!st) continue;
      if (!this._seen[id] || this._seen[id].obj !== st) {
        this._seen[id] = { obj: st, t: Date.now() };
        changed = true;
      }
    }
    return changed;
  }

  _live(id) {
    const seen = this._seen[id];
    const st = this._hass.states[id];
    if (!st || !st.attributes?.timeline) return null;
    const a = st.attributes;
    const drift = Math.max(0, (Date.now() - (seen?.t ?? Date.now())) / 1000);
    const dur = a.session.duration_s;
    let remaining = a.remaining_s;
    let elapsed = a.elapsed_s;
    let delay = a.delay_s;
    let startsIn = a.starts_in_s;
    if (a.status === "running") {
      remaining -= drift;
      elapsed += drift;
      if (delay != null) delay += Math.max(0, drift - Math.max(a.remaining_s, 0));
    } else if (a.status === "paused") {
      if (delay != null) delay += drift; // Pause verschiebt das Ende
    } else if (a.status === "idle") {
      if (startsIn != null) startsIn -= drift;
      const growing = a.projected_start && Date.parse(a.projected_start) <= Date.parse(a.snapshot_at) + 1000;
      if (delay != null && growing) delay += drift;
    }
    const planProgress = Math.min(1, Math.max(0, a.plan_progress + (dur > 0 ? drift / dur : 0)));
    return { a, drift, remaining, elapsed, delay, startsIn, planProgress, dur };
  }

  // ---------------------------------------------------------------- Rendering
  _fmtTime(iso) {
    if (!iso) return "–";
    return new Date(iso).toLocaleTimeString("de-DE", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: this._hass?.config?.time_zone,
    });
  }

  _build() {
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="head">
          <h1><span class="dot"></span>${esc(this._config.title)}</h1>
          <div class="tools">
            <div class="seg" role="group" aria-label="Darstellung">
              <button type="button" id="lpc" data-layout="pc" title="PC-Darstellung: Räume nebeneinander">${icon("monitor", 16)}<span>PC</span></button>
              <button type="button" id="lmob" data-layout="mobile" title="Mobile Darstellung: Räume untereinander">${icon("phone", 16)}<span>Mobil</span></button>
            </div>
            <span class="clock" id="clock"></span>
            <button class="btn" id="lock" type="button"></button>
            <button class="btn primary" id="upl" type="button" style="display:none">${icon("upload", 18)}<span>CSV hochladen</span></button>
            <input type="file" id="file" accept=".csv,text/csv,text/plain" hidden>
          </div>
          ${this._config.show_logo ? `<img class="logo" src="${esc(this._config.logo_url)}" alt="dispektrum – von und für Schule" title="dispektrum – von und für Schule">` : ""}
        </div>
        <form class="unlock" id="uform" hidden>
          <input type="password" id="pw" placeholder="Kennwort" autocomplete="off" aria-label="Kennwort">
          <button class="btn primary" type="submit">Freischalten</button>
          <button class="btn" type="button" id="ucancel">Abbrechen</button>
        </form>
        <div id="msg"></div>
        <div id="body"></div>
      </ha-card>`;
    const root = this.shadowRoot;
    root.getElementById("upl").addEventListener("click", () => root.getElementById("file").click());
    root.getElementById("file").addEventListener("change", (ev) => this._upload(ev));
    root.querySelectorAll("[data-layout]").forEach((btn) =>
      btn.addEventListener("click", () => {
        this._layout = btn.dataset.layout;
        try {
          localStorage.setItem("km_layout", this._layout);
        } catch (e) {
          /* ohne Speicher: gilt bis zum Neuladen */
        }
        this._render();
      })
    );
    root.getElementById("lock").addEventListener("click", () => {
      if (this._pw) return this._lock();
      this._showForm = !this._showForm;
      this._render();
      if (this._showForm) root.getElementById("pw").focus();
    });
    root.getElementById("ucancel").addEventListener("click", () => {
      this._showForm = false;
      root.getElementById("pw").value = "";
      this._render();
    });
    root.getElementById("uform").addEventListener("submit", (ev) => {
      ev.preventDefault();
      this._unlock(root.getElementById("pw").value);
    });
    root.addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-act]");
      if (b) this._control(b.dataset.act, b.dataset.room);
    });
    root.querySelector(".logo")?.addEventListener("error", (ev) => (ev.target.style.display = "none"));
    this._lockState = null;
    this._built = true;
  }

  // ---------------------------------------------------------------- Kennwort / Aktionen
  _flash(ok, text) {
    this._msg = { ok, text };
    clearTimeout(this._msgTimer);
    this._msgTimer = setTimeout(() => {
      this._msg = null;
      this._render();
    }, ok ? 8000 : 12000);
    this._render();
  }

  _setPw(pw) {
    this._pw = pw || null;
    try {
      if (pw) sessionStorage.setItem("km_pw", pw);
      else sessionStorage.removeItem("km_pw");
    } catch (e) {
      /* ohne Speicher: nur im Arbeitsspeicher */
    }
  }

  _lock(text) {
    this._setPw(null);
    this._showForm = false;
    if (text) this._flash(false, text);
    else this._render();
  }

  async _unlock(pw) {
    if (!pw) return;
    const field = this.shadowRoot.getElementById("pw");
    try {
      await this._hass.callWS({ type: `${DOMAIN}/unlock`, password: pw });
      this._setPw(pw);
      this._showForm = false;
      if (field) field.value = "";
      this._msg = null;
      this._render();
    } catch (err) {
      this._flash(false, err?.message || "Entsperren fehlgeschlagen.");
      if (field) {
        field.value = "";
        field.focus();
      }
    }
  }

  async _control(action, room) {
    if (!this._pw) return;
    try {
      const msg = { type: `${DOMAIN}/control`, password: this._pw, action };
      if (room) msg.room = room;
      await this._hass.callWS(msg);
    } catch (err) {
      if (err?.code === "invalid_password") this._lock(err.message || "Kennwort ungültig. Bitte erneut entsperren.");
      else this._flash(false, err?.message || "Aktion fehlgeschlagen.");
    }
  }

  async _upload(ev) {
    const file = ev.target.files?.[0];
    ev.target.value = "";
    if (!file) return;
    try {
      const resp = await this._hass.fetchWithAuth(`/api/${DOMAIN}/upload?mode=replace`, {
        method: "POST",
        body: file,
        headers: { "X-KM-Password": encodeURIComponent(this._pw || "") },
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        if (resp.status === 403) this._setPw(null); // Kennwort abgelehnt: wieder sperren
        throw new Error(data.error || `HTTP ${resp.status}`);
      }
      const warn = data.errors?.length ? ` Hinweise: ${data.errors.join("; ")}` : "";
      this._flash(true, `${data.imported} Einträge importiert (${(data.rooms || []).join(", ")}).${warn}`);
    } catch (err) {
      this._flash(false, `Import fehlgeschlagen: ${err.message}`);
    }
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._built) this._build();
    const root = this.shadowRoot;
    this._track();

    const mobile = this._layout === "mobile";
    root.querySelector("ha-card").classList.toggle("mobile", mobile);
    root.querySelectorAll("[data-layout]").forEach((btn) => {
      const on = btn.dataset.layout === this._layout;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    root.getElementById("clock").textContent = new Date().toLocaleString(
      "de-DE",
      mobile
        ? { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: this._hass.config?.time_zone }
        : {
            weekday: "long",
            day: "2-digit",
            month: "2-digit",
            year: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
            timeZone: this._hass.config?.time_zone,
          }
    );
    const unlocked = !!this._pw;
    root.getElementById("upl").style.display = this._config.show_upload && unlocked ? "" : "none";
    if (this._lockState !== unlocked) {
      this._lockState = unlocked;
      const lockBtn = root.getElementById("lock");
      lockBtn.innerHTML = unlocked ? `${icon("unlock", 18)}<span>Sperren</span>` : `${icon("lock", 18)}<span>Entsperren</span>`;
      lockBtn.title = unlocked ? "Bedienung wieder sperren" : "Mit Kennwort Buttons und Upload freischalten";
    }
    root.getElementById("uform").hidden = unlocked || !this._showForm;

    const msg = root.getElementById("msg");
    msg.innerHTML = this._msg ? `<div class="note ${this._msg.ok ? "okn" : "badn"}">${esc(this._msg.text)}</div>` : "";

    const scroll = {};
    root.querySelectorAll(".tl[data-room]").forEach((el) => (scroll[el.dataset.room] = el.scrollTop));

    const ids = this._entityIds().filter((id) => this._hass.states[id]?.attributes?.timeline);
    // PC: Räume nebeneinander (Standard 2 Spalten), Mobil: untereinander
    const cfgCols = Number.parseInt(this._config.columns, 10);
    const cols = mobile ? 1 : Math.max(1, Math.min(cfgCols > 0 ? cfgCols : 2, ids.length));
    root.getElementById("body").innerHTML = ids.length
      ? `<div class="grid ${mobile ? "m" : "pc"}" style="grid-template-columns:repeat(${cols},minmax(0,1fr))">${ids.map((id) => this._room(id)).join("")}</div>`
      : `<div class="empty">Noch kein Konferenzplan geladen.<br>Mit „Entsperren" und dem Kennwort lässt sich eine CSV-Datei hochladen.</div>`;

    root.querySelectorAll(".tl[data-room]").forEach((el) => {
      if (scroll[el.dataset.room] != null) el.scrollTop = scroll[el.dataset.room];
    });
  }

  _room(id) {
    const L = this._live(id);
    const { a } = L;
    const room = esc(a.room);
    const status = a.status;
    const overrun = status !== "idle" && status !== "finished" && L.remaining < 0;
    const dInfo = delayInfo(L.delay);

    // Ring
    let progress = 0;
    let ringCls = "ok";
    if (status === "running" || status === "paused") {
      progress = L.dur > 0 ? Math.min(1, Math.max(0, L.elapsed / L.dur)) : 0;
      if (overrun) {
        progress = 1;
        ringCls = "bad";
      } else if (L.remaining < 300) ringCls = "warn";
    } else if (status === "finished") {
      progress = 1;
    }
    const startsIn = L.startsIn;
    const lateStart = status === "idle" && startsIn != null && startsIn < 0;

    // Mitte
    let time;
    let sub1;
    let timeCls = "";
    if (status === "idle") {
      time = clock(L.dur);
      timeCls = "muted";
      sub1 = lateStart
        ? `<span class="bad">Start überfällig ${clock(-startsIn)}</span>`
        : `Start geplant in ${clock(startsIn ?? 0)}`;
    } else if (status === "finished") {
      time = clock(L.elapsed);
      sub1 = "Ist-Dauer";
    } else {
      time = (overrun ? "+" : "") + clock(L.remaining);
      timeCls = overrun ? "bad" : L.remaining < 300 ? "warn" : "";
      sub1 = overrun ? '<span class="bad">Überzug</span>' : status === "paused" ? "pausiert" : "verbleibend";
    }

    // Statusbadge
    const badge = {
      idle: lateStart ? ["bad", "● wartet (überfällig)"] : ["muted", "○ wartet"],
      running: [overrun ? "bad" : L.remaining < 300 ? "warn" : "okb", overrun ? "● Überzug" : "● läuft"],
      paused: ["warn", "❚❚ pausiert"],
      finished: ["muted", "✓ beendet"],
    }[status];

    // Zeilen unter dem Ring
    const lines = [`Plan ${this._fmtTime(a.session.planned_start)} – ${this._fmtTime(a.session.planned_end)}`];
    if (a.start_delay_s != null) {
      const sd = delayInfo(a.start_delay_s);
      const actual = a.timeline.find((t) => t.index === a.index)?.actual_start;
      lines.push(
        `Ist-Start ${this._fmtTime(actual)} <span class="${sd.cls}">${sd.cls === "ok" ? "(pünktlich)" : `(${sd.short})`}</span>`
      );
    }
    if (status !== "finished" && a.projected_end) {
      lines.push(
        `Prognose Ende ${this._fmtTime(a.projected_end)}${dInfo && dInfo.cls !== "ok" ? ` <span class="${dInfo.cls}">(${dInfo.short})</span>` : ""}`
      );
    }
    if (status === "finished") {
      const e = a.timeline.find((t) => t.index === a.index);
      lines.push(`Ist-Ende ${this._fmtTime(e?.actual_end)}`);
    }

    // Steuerung
    const running = status === "running";
    const mainIcon = running ? "pause" : "play";
    const mainTitle = running ? "Pausieren" : status === "paused" ? "Fortsetzen" : "Jetzt starten";
    const canFinish = status === "running" || status === "paused";
    const controls = `
      <div class="controls">
        <button class="ctrl" data-act="previous" data-room="${room}" title="Vorherige Konferenz" ${a.index <= 0 ? "disabled" : ""}>${icon("prev")}</button>
        <button class="ctrl" data-act="reset" data-room="${room}" title="Zurücksetzen">${icon("reset")}</button>
        <button class="ctrl main" data-act="toggle" data-room="${room}" title="${mainTitle}">${icon(mainIcon, 26)}</button>
        <button class="ctrl" data-act="restart" data-room="${room}" title="Neu starten">${icon("restart")}</button>
        <button class="ctrl" data-act="finish" data-room="${room}" title="Konferenz beenden" ${canFinish ? "" : "disabled"}>${icon("stop")}</button>
        <button class="ctrl" data-act="next" data-room="${room}" title="Nächste Konferenz" ${a.index + 1 >= a.count ? "disabled" : ""}>${icon("next")}</button>
      </div>`;

    // Warnung: Prognose ergibt ein Ende deutlich vor dem Plan
    let early = "";
    const warnS = a.early_warn_s || EARLY_WARN_DEFAULT_S;
    if ((status === "running" || status === "paused") && L.delay != null && L.delay <= -warnS) {
      const mins = Math.round(-L.delay / 60);
      const n = a.next_session;
      early = `<div class="early-warn" role="alert"><b>⚠ Endet voraussichtlich ca. ${mins} Min. früher</b> (${this._fmtTime(new Date(Date.parse(a.session.planned_end) + L.delay * 1000).toISOString())} statt ${this._fmtTime(a.session.planned_end)}).${
        n ? ` Die nächste Konferenz „${esc(n.name)}"${n.teacher ? ` (${esc(n.teacher)})` : ""} könnte entsprechend früher beginnen` : ""
      }</div>`;
    }

    // Nächste Konferenz
    let next = "";
    if (a.next_session) {
      const n = a.next_session;
      const nd = delayInfo(n.delay_start_s);
      next = `<div class="next"><span class="lbl">Als Nächstes</span> ${esc(n.name)}${n.teacher ? ` <span class="t">· ${esc(n.teacher)}</span>` : ""}
        <span class="t">Plan ${this._fmtTime(n.planned_start)} → voraussichtlich ${this._fmtTime(n.projected_start)}</span>
        ${nd && nd.cls !== "ok" ? `<span class="chip ${nd.cls}">${nd.short}</span>` : ""}</div>`;
    }

    return `
      <section class="room">
        <div class="room-head">
          <div>
            <div class="room-name">${room}</div>
            <div class="conf-title">${esc(a.session.name)}</div>
            ${a.session.teacher ? `<div class="teacher"><span>Klassenlehrer:</span> ${esc(a.session.teacher)}</div>` : ""}
            <div class="idx">Konferenz ${a.index + 1} von ${a.count}</div>
          </div>
          <div class="badges">
            <span class="badge ${badge[0]}">${badge[1]}</span>
            ${dInfo && status !== "finished" ? `<span class="chip big ${dInfo.cls}">${dInfo.text}</span>` : ""}
          </div>
        </div>
        <div class="ring-wrap">
          <svg viewBox="0 0 260 260">
            <circle cx="130" cy="130" r="${RING_R}" class="ring-bg"/>
            <circle cx="130" cy="130" r="${RING_R}" class="ring ${ringCls}" stroke-dasharray="${RING_C}" stroke-dashoffset="${RING_C * (1 - progress)}" transform="rotate(-90 130 130)"/>
            <circle cx="130" cy="130" r="${PLAN_R}" class="plan-bg"/>
            <circle cx="130" cy="130" r="${PLAN_R}" class="plan-ring" stroke-dasharray="${PLAN_C}" stroke-dashoffset="${PLAN_C * (1 - L.planProgress)}" transform="rotate(-90 130 130)"><title>Soll-Fortschritt laut Plan</title></circle>
          </svg>
          <div class="center">
            <div class="time ${timeCls}">${time}</div>
            <div class="sub">${sub1}</div>
          </div>
        </div>
        <div class="lines">${lines.map((l) => `<div>${l}</div>`).join("")}</div>
        ${early}
        ${this._pw ? controls : ""}
        ${next}
        ${this._config.show_timeline ? this._timeline(L, a.room) : ""}
      </section>`;
  }

  _timeline(L, roomName) {
    const { a } = L;
    const limit = Number.parseInt(this._config.timeline_items, 10);
    const all = a.timeline || [];
    const tl = limit > 0 ? all.filter((t) => t.index >= a.index && t.index <= a.index + limit) : all;
    const more = limit > 0 ? Math.max(0, a.count - 1 - a.index - limit) : 0;
    if (!tl.length) return "";
    const nowSrv = Date.parse(a.snapshot_at) + L.drift * 1000;
    const stamps = [nowSrv];
    for (const t of tl)
      for (const k of ["planned_start", "planned_end", "projected_start", "projected_end"])
        if (t[k]) stamps.push(Date.parse(t[k]));
    let min = Math.min(...stamps);
    let max = Math.max(...stamps);
    const padMs = (max - min) * 0.02 || 60000;
    min -= padMs;
    max += padMs;
    const span = max - min;
    const pct = (x) => ((Date.parse(x) - min) / span) * 100;
    const pctMs = (ms) => ((ms - min) / span) * 100;

    // Achsen-Ticks
    const spanMin = span / 60000;
    const step = [10, 15, 30, 60, 120, 240].find((s) => spanMin / s <= 8) || 240;
    const tz = this._hass.config?.time_zone;
    const hm = (ms) => new Date(ms).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", timeZone: tz });
    const stepMs = step * 60000;
    // auf lokale Minuten-Raster runden (Zeitzonen mit vollen Stunden-Offsets)
    let tick = Math.ceil(min / stepMs) * stepMs;
    const ticks = [];
    for (; tick <= max; tick += stepMs) ticks.push(tick);

    const rows = tl
      .map((t) => {
        const di = delayInfo(t.delay_end_s);
        const cls = t.status === "skipped" ? "" : di?.cls === "bad" ? "bad" : "ok";
        const left = t.projected_start ? pct(t.projected_start) : 0;
        const width = t.projected_start && t.projected_end ? Math.max(pct(t.projected_end) - left, 0.6) : 0;
        const lead =
          t.projected_start && (t.delay_start_s ?? 0) > DELAY_TOLERANCE_S
            ? `<div class="lead" style="left:${pct(t.planned_start)}%;width:${Math.max(pct(t.projected_start) - pct(t.planned_start), 0.4)}%"></div>`
            : "";
        const current = t.index === a.index;
        return `
        <div class="row ${current ? "cur" : ""} ${t.status}">
          <div class="rl"><span class="rn">${esc(t.name)}</span>${di && t.status !== "skipped" && !(t.status === "idle" && di.cls === "ok") ? `<span class="chip ${di.cls}">${di.short}</span>` : ""}</div>
          <div class="track">
            <div class="planbar" style="left:${pct(t.planned_start)}%;width:${pct(t.planned_end) - pct(t.planned_start)}%"></div>
            ${lead}
            ${width ? `<div class="bar ${cls} ${t.status}" style="left:${left}%;width:${width}%"></div>` : ""}
          </div>
        </div>`;
      })
      .join("");

    return `
      <div class="tlhead"><span>Zeitverlauf</span>
        <span class="legend"><i class="lg plan"></i>Plan <i class="lg ok"></i>Ist/Prognose <i class="lg bad"></i>Verzug</span>
      </div>
      <div class="tl" data-room="${esc(roomName)}">
        <div class="tlin">
          <div class="axis">${ticks.map((x) => `<span style="left:${pctMs(x)}%">${hm(x)}</span>`).join("")}</div>
          <div class="rows">
            ${ticks.map((x) => `<div class="gl" style="left:${pctMs(x)}%"></div>`).join("")}
            ${rows}
            <div class="now" style="left:${pctMs(nowSrv)}%"><b>jetzt</b></div>
          </div>
        </div>
      </div>
      ${more > 0 ? `<div class="more">+ ${more} weitere Konferenz${more === 1 ? "" : "en"} folgen</div>` : ""}`;
  }
}

const STYLE = `
  :host { display:block;
    --km-text: var(--primary-text-color, #e6e9ed);
    --km-muted: var(--secondary-text-color, #8b95a3);
    --km-card: var(--ha-card-background, var(--card-background-color, #1c2128));
    --km-inner: var(--secondary-background-color, #232a33);
    --km-line: var(--divider-color, #2c3440);
    --km-accent: var(--primary-color, #03a9f4);
    --km-ok: #43a047; --km-warn: #ffb300; --km-bad: #e53935;
  }
  ha-card { padding:16px; color:var(--km-text); background:var(--km-card); display:block; border-radius:var(--ha-card-border-radius,12px); }
  .head { display:flex; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:14px; }
  .head h1 { order:1; }
  .head .tools { order:2; margin-left:auto; justify-content:flex-end; }
  .logo { order:3; width:72px; height:72px; border-radius:50%; flex-shrink:0; }
  .mobile .head .tools { order:3; flex:1 1 100%; margin-left:0; justify-content:flex-start; }
  .mobile .head h1 { flex:1 1 auto; }
  .mobile .logo { order:2; width:56px; height:56px; }
  .teacher { font-size:14px; margin-top:4px; }
  .teacher span { color:var(--km-muted); }
  h1 { font-size:20px; font-weight:500; margin:0; display:flex; align-items:center; gap:10px; }
  .dot { width:10px; height:10px; border-radius:50%; background:var(--km-ok); box-shadow:0 0 8px var(--km-ok); }
  .tools { display:flex; align-items:center; gap:12px; flex-wrap:wrap; }
  .clock { color:var(--km-muted); font-variant-numeric:tabular-nums; font-size:15px; }
  .btn { display:inline-flex; align-items:center; gap:8px; border:1px solid var(--km-line); background:var(--km-inner); color:var(--km-text); border-radius:10px; padding:8px 14px; font:inherit; font-size:14px; cursor:pointer; }
  .btn.primary { background:var(--km-accent); border-color:var(--km-accent); color:#fff; font-weight:600; }
  .unlock { display:flex; gap:8px; align-items:center; flex-wrap:wrap; justify-content:flex-end; margin:-4px 0 12px; }
  .unlock[hidden] { display:none; }
  .unlock input { flex:1 1 180px; max-width:280px; padding:8px 12px; border-radius:10px; border:1px solid var(--km-line); background:var(--km-inner); color:var(--km-text); font:inherit; font-size:14px; }
  .more { text-align:center; font-size:12px; color:var(--km-muted); padding-top:6px; }
  .early-warn { margin:0 0 12px; padding:10px 14px; border-radius:10px; font-size:14px; line-height:1.4; background:rgba(255,179,0,.16); color:var(--km-warn); border:1px solid rgba(255,179,0,.45); }
  .note { padding:10px 14px; border-radius:10px; font-size:14px; margin-bottom:12px; }
  .okn { background:rgba(67,160,71,.16); color:var(--km-ok); }
  .badn { background:rgba(229,57,53,.16); color:var(--km-bad); }
  .empty { text-align:center; color:var(--km-muted); padding:48px 12px; line-height:1.7; }
  .grid { display:grid; gap:16px; }
  .seg { display:inline-flex; border:1px solid var(--km-line); border-radius:10px; overflow:hidden; }
  .seg button { display:inline-flex; align-items:center; gap:6px; padding:7px 12px; background:var(--km-inner); color:var(--km-muted); border:0; font:inherit; font-size:14px; cursor:pointer; }
  .seg button + button { border-left:1px solid var(--km-line); }
  .seg button.on { background:var(--km-accent); color:#fff; font-weight:600; }
  .grid.m .room { padding:14px; }
  .grid.m .ring-wrap { width:210px; }
  .grid.m .time { font-size:38px; }
  .grid.m .conf-title { font-size:16px; }
  .grid.m .controls { gap:6px; }
  .grid.m .ctrl { width:42px; height:42px; }
  .grid.m .ctrl.main { width:52px; height:52px; }
  .grid.m .lines { font-size:14px; }
  .grid.pc .room-head { min-height:84px; }
  .room { background:var(--km-inner); border:1px solid var(--km-line); border-radius:16px; padding:18px; min-width:0; }
  .room-head { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; }
  .room-name { font-size:14px; font-weight:600; color:var(--km-muted); }
  .conf-title { font-size:18px; font-weight:500; margin-top:3px; }
  .idx { font-size:12px; color:var(--km-muted); margin-top:2px; }
  .badges { display:flex; flex-direction:column; align-items:flex-end; gap:6px; flex-shrink:0; }
  .badge { font-size:12px; font-weight:600; padding:4px 10px; border-radius:20px; white-space:nowrap; }
  .badge.okb { background:rgba(67,160,71,.18); color:var(--km-ok); }
  .badge.warn { background:rgba(255,179,0,.18); color:var(--km-warn); }
  .badge.bad { background:rgba(229,57,53,.2); color:var(--km-bad); }
  .badge.muted { background:rgba(139,149,163,.18); color:var(--km-muted); }
  .chip { font-size:11px; font-weight:700; padding:2px 8px; border-radius:10px; white-space:nowrap; font-variant-numeric:tabular-nums; }
  .chip.big { font-size:13px; padding:4px 12px; border-radius:20px; }
  .chip.bad { background:var(--km-bad); color:#fff; }
  .chip.ok { background:rgba(139,149,163,.2); color:var(--km-muted); }
  .chip.early { background:rgba(67,160,71,.2); color:var(--km-ok); }
  .bad { color:var(--km-bad); font-weight:600; }
  .warn { color:var(--km-warn); }
  .early { color:var(--km-ok); font-weight:600; }
  .muted { color:var(--km-muted); }
  .ring-wrap { position:relative; width:240px; max-width:100%; margin:10px auto 4px; aspect-ratio:1; }
  .ring-wrap svg { width:100%; height:100%; display:block; }
  circle { fill:none; }
  .ring-bg { stroke:var(--km-line); stroke-width:14; }
  .ring { stroke-width:14; stroke-linecap:round; transition:stroke-dashoffset .9s linear; }
  .ring.ok { stroke:var(--km-ok); } .ring.warn { stroke:var(--km-warn); } .ring.bad { stroke:var(--km-bad); }
  .plan-bg { stroke:var(--km-line); stroke-width:3; opacity:.6; }
  .plan-ring { stroke:var(--km-muted); stroke-width:3; stroke-linecap:round; }
  .center { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; }
  .time { font-size:44px; font-weight:300; font-variant-numeric:tabular-nums; letter-spacing:-1px; line-height:1.1; }
  .sub { font-size:13px; color:var(--km-muted); margin-top:4px; }
  .lines { text-align:center; font-size:13px; color:var(--km-muted); line-height:1.65; margin-bottom:6px; }
  .controls { display:flex; justify-content:center; gap:8px; margin:12px 0 14px; flex-wrap:wrap; }
  .ctrl { width:42px; height:42px; border-radius:50%; border:1px solid var(--km-line); background:var(--km-card); color:var(--km-text); display:flex; align-items:center; justify-content:center; cursor:pointer; padding:0; }
  .ctrl.main { width:52px; height:52px; background:var(--km-accent); border-color:var(--km-accent); color:#fff; }
  .ctrl:disabled { opacity:.35; cursor:default; }
  .ctrl:not(:disabled):hover { filter:brightness(1.15); }
  .next { font-size:13px; padding:9px 12px; background:var(--km-card); border-radius:10px; margin-bottom:14px; display:flex; flex-wrap:wrap; gap:4px 8px; align-items:center; }
  .next .lbl { color:var(--km-muted); text-transform:uppercase; font-size:11px; letter-spacing:.06em; }
  .next .t { color:var(--km-muted); }
  .tlhead { display:flex; justify-content:space-between; align-items:center; font-size:12px; color:var(--km-muted); text-transform:uppercase; letter-spacing:.08em; margin-bottom:6px; gap:8px; flex-wrap:wrap; }
  .legend { text-transform:none; letter-spacing:0; display:flex; align-items:center; gap:6px; }
  .lg { display:inline-block; width:14px; height:6px; border-radius:3px; margin-left:6px; }
  .lg.plan { background:var(--km-muted); opacity:.55; } .lg.ok { background:var(--km-ok); } .lg.bad { background:var(--km-bad); }
  .tl { max-height:300px; overflow-y:auto; overflow-x:hidden; }
  .tlin { padding:0 4px; }
  .axis { position:relative; height:16px; font-size:10px; color:var(--km-muted); }
  .axis span { position:absolute; transform:translateX(-50%); white-space:nowrap; font-variant-numeric:tabular-nums; }
  .rows { position:relative; }
  .gl { position:absolute; top:0; bottom:0; width:1px; background:var(--km-line); opacity:.7; }
  .row { position:relative; padding:5px 0 3px; opacity:1; }
  .row.cur { background:linear-gradient(90deg, rgba(3,169,244,.10), transparent); }
  .row.skipped, .row.finished { opacity:.6; }
  .rl { display:flex; align-items:center; gap:8px; font-size:12px; margin-bottom:3px; min-width:0; position:relative; }
  .rn { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .row.cur .rn { font-weight:600; }
  .track { position:relative; height:12px; }
  .planbar { position:absolute; top:0; height:3px; border-radius:2px; background:var(--km-muted); opacity:.55; }
  .lead { position:absolute; top:0; height:3px; border-radius:2px; background:var(--km-bad); }
  .bar { position:absolute; top:5px; height:7px; border-radius:4px; }
  .bar.ok { background:var(--km-ok); } .bar.bad { background:var(--km-bad); }
  .bar.idle { background:transparent; border:1.5px dashed var(--km-muted); height:7px; box-sizing:border-box; }
  .bar.idle.ok { border-color:var(--km-muted); } .bar.idle.bad { border-color:var(--km-bad); background:rgba(229,57,53,.25); }
  .bar.running { box-shadow:0 0 8px currentColor; }
  .bar.running.ok { color:var(--km-ok); } .bar.running.bad { color:var(--km-bad); }
  .now { position:absolute; top:0; bottom:0; width:2px; background:var(--km-accent); pointer-events:none; z-index:2; }
  .now b { position:absolute; top:-1px; left:4px; font-size:10px; color:var(--km-accent); font-weight:600; }
`;

if (!customElements.get(CARD_TAG)) customElements.define(CARD_TAG, KonferenzManagerCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === CARD_TAG))
  window.customCards.push({
    type: CARD_TAG,
    name: "Konferenz-Manager",
    description: "Countdown, Verzug und Zeitverlauf für parallele Konferenzräume.",
  });
