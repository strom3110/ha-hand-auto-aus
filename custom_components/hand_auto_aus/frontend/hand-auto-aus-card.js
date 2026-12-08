/* Hand Automatik Aus – Wochenplan-Karte
 *
 *   type: custom:hand-auto-aus-card
 *   # ohne entity: Dropdown mit allen Gruppen
 *   entity: binary_sensor.<gruppe>_..._soll   # optional: feste Gruppe, kein Dropdown
 *   title: Steckdosen                        # optional
 *   einstellungen: true                      # optional: Einstellungen aufgeklappt starten
 */
const HAA_VERSION = "1.5.1";
const HAA_DOMAIN = "hand_auto_aus";
const HAA_DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
const HAA_MONTHS = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
const HAA_GROUP_MODES = [["hand", "Hand Ein"], ["auto", "Automatik"], ["aus", "Aus"], ["manuell", "Manuell"]];
const HAA_OUT_MODES = [["gruppe", "Wie Gruppe"], ["hand", "Hand"], ["auto", "Auto"], ["aus", "Aus"], ["manuell", "Manuell"]];
const HAA_MODE_TEXT = { gruppe: "Wie Gruppe", hand: "Hand Ein", auto: "Automatik", aus: "Aus", manuell: "Manuell" };
const HAA_STORE = "hand-auto-aus-card:gruppe";

const haaEsc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const haaHours = (t) => {
  const [h, m] = String(t).split(":").map(Number);
  return h + (m || 0) / 60;
};
const haaHM = (t) => String(t || "").slice(0, 5);

class HandAutoAusCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._open = !!this._config.einstellungen;
    this._lastKey = null;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
      this.shadowRoot.addEventListener("change", (ev) => this._onChange(ev));
      this.shadowRoot.addEventListener("focusout", (ev) => this._onLeave(ev));
      this.shadowRoot.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" && ev.target.dataset && ev.target.dataset.time) ev.target.blur();
      });
    }
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const key = this._key();
    if (key === this._lastKey) return;
    // Nicht neu zeichnen, während ein Eingabefeld bearbeitet wird
    const active = this.shadowRoot && this.shadowRoot.activeElement;
    if (active && active.tagName === "INPUT") return;
    this._lastKey = key;
    this._render();
  }

  connectedCallback() {
    this._timer = setInterval(() => {
      if (!this._hass) return;
      this._lastKey = null;
      this.hass = this._hass;
    }, 60000);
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
    return {};
  }

  // ---------------------------------------------------------------- Daten
  _groups() {
    const st = this._hass.states;
    return Object.keys(st)
      .filter((id) => id.startsWith("binary_sensor.") && st[id].attributes.karte === 1)
      .map((id) => ({ id, name: st[id].attributes.gruppe || id }))
      .sort((a, b) => a.name.localeCompare(b.name, "de"));
  }

  _selected(groups) {
    if (this._config.entity) return this._config.entity;
    const ids = groups.map((g) => g.id);
    if (this._sel && ids.includes(this._sel)) return this._sel;
    let stored = null;
    try {
      stored = window.localStorage.getItem(HAA_STORE);
    } catch (e) {
      stored = null;
    }
    if (stored && ids.includes(stored)) return stored;
    return ids[0];
  }

  _key() {
    if (!this._hass) return "";
    const groups = this._config.entity ? [] : this._groups();
    const sel = this._selected(groups);
    const s = sel && this._hass.states[sel];
    if (!s) return "missing|" + groups.map((g) => g.id).join(",");
    const a = s.attributes;
    const ids = [a.betriebsart_entitaet];
    for (const o of a.ausgaenge_details || []) ids.push(o.modus_entitaet, o.rueckmeldung_entitaet);
    return [
      sel,
      this._open,
      groups.map((g) => g.id + g.name).join(","),
      s.state + JSON.stringify(a),
      ...ids.filter(Boolean).map((id) => (this._hass.states[id] ? this._hass.states[id].state : "-")),
    ].join("|");
  }

  _refresh() {
    this._lastKey = null;
    this.hass = this._hass;
  }

  // ------------------------------------------------------------- Ereignisse
  _onClick(ev) {
    const el = ev.composedPath().find((n) => n.dataset && Object.keys(n.dataset).length);
    if (!el) return;
    const d = el.dataset;
    if (d.info) {
      this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: d.info }, bubbles: true, composed: true }));
    } else if (d.entity && d.option) {
      this._hass.callService("select", "select_option", { entity_id: d.entity, option: d.option });
    } else if (d.toggle) {
      this._hass.callService("switch", "toggle", { entity_id: d.toggle });
    } else if (d.action === "settings") {
      this._open = !this._open;
      this._refresh();
    } else if (d.nav) {
      window.history.pushState(null, "", d.nav);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }
  }

  _onChange(ev) {
    const el = ev.target;
    if (el.dataset.group !== undefined) {
      this._sel = el.value;
      try {
        window.localStorage.setItem(HAA_STORE, el.value);
      } catch (e) {
        /* Speicher nicht verfügbar */
      }
      el.blur();
      this._lastKey = null;
      this._render(); // sofort die gewählte Gruppe zeigen
      return;
    } else if (el.dataset.time) {
      return; // Zeit wird erst beim Verlassen des Feldes übernommen (_onLeave)
    }
    this._refresh();
  }

  _onLeave(ev) {
    const el = ev.target;
    // Zeitfeld: erst jetzt senden, damit Zwischenwerte beim Tippen nicht schalten
    if (el.dataset && el.dataset.time && el.value && el.value !== el.defaultValue) {
      this._hass.callService("time", "set_value", { entity_id: el.dataset.time, time: `${el.value}:00` });
      el.defaultValue = el.value;
    }
    setTimeout(() => this._refresh(), 0);
  }

  // -------------------------------------------------------------- Zeichnen
  _segments(day, z, wd) {
    const profile = (d) => (d % 7 >= 5 ? z.wochenende : z.werktag);
    const segs = [];
    if (wd[day]) {
      for (const [a, b] of profile(day)) {
        const s = haaHours(a), e = haaHours(b);
        if (s === e) continue;
        segs.push(s < e ? [s, e, day >= 5] : [s, 24, day >= 5]);
      }
    }
    const prev = (day + 6) % 7;
    if (wd[prev]) {
      for (const [a, b] of profile(prev)) {
        const s = haaHours(a), e = haaHours(b);
        if (s > e) segs.push([0, e, prev >= 5]);
      }
    }
    return segs;
  }

  _pills(entity, current, modes) {
    if (!entity) return "";
    return modes
      .map(([v, t]) => `<button class="pill ${v === current ? "on" : ""}" data-entity="${haaEsc(entity)}" data-option="${v}">${t}</button>`)
      .join("");
  }

  _week(a, monthOff) {
    const now = new Date();
    const today = (now.getDay() + 6) % 7;
    const nowPos = ((now.getHours() + now.getMinutes() / 60) / 24) * 100;
    if (!a.zeiten) {
      return a.zeitplan_helfer
        ? `<div class="msg" data-info="${haaEsc(a.zeitplan_helfer)}">Schaltzeiten kommen aus dem Zeitplan-Helfer ${haaEsc(a.zeitplan_helfer)} – antippen zum Öffnen.</div>`
        : "";
    }
    const wd = a.wochentage || [true, true, true, true, true, true, true];
    const rows = HAA_DAYS.map((name, d) => {
      const segs = this._segments(d, a.zeiten, wd)
        .map(([s, e, we]) => `<div class="seg ${we ? "we" : "wt"} ${monthOff ? "off" : ""}" style="left:${(s / 24) * 100}%;width:${((e - s) / 24) * 100}%"></div>`)
        .join("");
      const nowLine = d === today ? `<div class="now" style="left:${nowPos}%"></div>` : "";
      return `<div class="row ${d === today ? "today" : ""} ${wd[d] ? "" : "free"}">
        <span class="day">${name}${d === today ? " · heute" : ""}${wd[d] ? "" : " · frei"}</span>
        <div class="bar">${segs}${nowLine}</div></div>`;
    }).join("");
    return `${rows}<div class="row"><span></span><div class="axis"><span>0</span><span>6</span><span>12</span><span>18</span><span>24</span></div></div>`;
  }

  _outputs(a) {
    const hass = this._hass;
    const rows = (a.ausgaenge_details || []).map((o) => {
      const fb = o.rueckmeldung_entitaet ? hass.states[o.rueckmeldung_entitaet] : null;
      const ist = fb ? fb.state : null;
      const mode = (o.modus_entitaet && hass.states[o.modus_entitaet]?.state) || o.modus;
      let cls = "aus", txt = "aus";
      if (o.stoerung) {
        cls = "err";
        txt = "Störung";
      } else if ((ist ?? (o.soll ? "on" : "off")) === "on") {
        cls = "ein";
        txt = "ein";
      }
      const detail = `Soll ${o.soll === null ? "–" : o.soll ? "ein" : "aus"}${ist ? ` · Ist ${ist === "on" ? "ein" : ist === "off" ? "aus" : ist}` : ""}${
        mode === "gruppe" ? ` · ${HAA_MODE_TEXT[o.wirksam] || o.wirksam}` : ""
      }`;
      return `<div class="out">
        <div class="oname" data-info="${haaEsc(o.soll_entitaet || "")}"><ha-icon icon="mdi:power-socket-de"></ha-icon><span>${haaEsc(o.name)}</span></div>
        <div class="opills">${this._pills(o.modus_entitaet, mode, HAA_OUT_MODES)}</div>
        <div class="ostate ${cls}" data-info="${haaEsc(o.rueckmeldung_entitaet || o.soll_entitaet || "")}">
          <span class="st"><span class="dot"></span>${txt}</span><small>${detail}</small></div>
      </div>`;
    });
    return rows.join("") || '<div class="msg">Noch keine Steckdose in dieser Gruppe.</div>';
  }

  _settings(a) {
    if (!this._open) return "";
    const parts = [];
    const ze = a.zeit_entitaeten;
    if (ze && a.zeiten) {
      const block = (label, prefix, vals) => `
        <div class="sblock"><div class="slabel">${label}</div>
          <div class="times">${[0, 1]
            .map(
              (i) => `
              <div class="win"><span>Zeit ${i + 1}</span>
                <input type="time" step="60" value="${haaHM(vals[i][0])}" data-time="${haaEsc(ze[`${prefix}zeit_${i + 1}_ein`])}" aria-label="${label} Zeit ${i + 1} Ein">
                <span class="dash">–</span>
                <input type="time" step="60" value="${haaHM(vals[i][1])}" data-time="${haaEsc(ze[`${prefix}zeit_${i + 1}_aus`])}" aria-label="${label} Zeit ${i + 1} Aus">
              </div>`
            )
            .join("")}
          </div></div>`;
      parts.push(block("Werktag (Mo–Fr)", "", a.zeiten.werktag));
      parts.push(block("Wochenende (Sa, So)", "wochenende_", a.zeiten.wochenende));
      parts.push(`<div class="hint">Ein = Aus schaltet ein Zeitfenster ab. Ein Fenster über Mitternacht gehört zum Starttag.</div>`);
    }
    if (a.wochentag_entitaeten) {
      parts.push(
        `<div class="sblock"><div class="slabel">Wochentage</div><div class="chips">${HAA_DAYS.map(
          (n, i) => `<button class="chip ${a.wochentage[i] ? "on" : ""}" data-toggle="${haaEsc(a.wochentag_entitaeten[i])}">${n}</button>`
        ).join("")}</div></div>`
      );
    }
    if (a.monat_entitaeten) {
      parts.push(
        `<div class="sblock"><div class="slabel">Monate</div><div class="chips">${HAA_MONTHS.map(
          (n, i) => `<button class="chip ${a.monate[i] ? "on" : ""}" data-toggle="${haaEsc(a.monat_entitaeten[i])}">${n}</button>`
        ).join("")}</div></div>`
      );
    }
    const cfg = `/config/integrations/integration/${HAA_DOMAIN}`;
    parts.push(`<div class="links">
      <button class="link" data-nav="${cfg}"><ha-icon icon="mdi:plus"></ha-icon>Steckdose hinzufügen</button>
      <button class="link" data-nav="${cfg}"><ha-icon icon="mdi:cog-outline"></ha-icon>Kalender, Rückmeldung, stündliches Senden</button>
    </div>`);
    return `<div class="settings">${parts.join("")}</div>`;
  }

  _render() {
    if (!this.shadowRoot || !this._config || !this._hass) return;
    const groups = this._config.entity ? [] : this._groups();
    const sel = this._selected(groups);
    const s = sel && this._hass.states[sel];
    const cfg = `/config/integrations/integration/${HAA_DOMAIN}`;

    if (!s || s.attributes.karte !== 1) {
      this.shadowRoot.innerHTML = `<ha-card><div class="pad"><div class="msg">${
        this._config.entity
          ? `Entität <b>${haaEsc(this._config.entity)}</b> nicht gefunden oder keine Hand-Automatik-Aus-Gruppe.`
          : "Noch keine Gruppe vorhanden."
      }</div><button class="link" data-nav="${cfg}"><ha-icon icon="mdi:plus"></ha-icon>Gruppe anlegen</button></div></ha-card>${this._style()}`;
      return;
    }

    const a = s.attributes;
    const now = new Date();
    const groupMode = (a.betriebsart_entitaet && this._hass.states[a.betriebsart_entitaet]?.state) || a.betriebsart;
    const monthOff = a.monate && !a.monate[now.getMonth()];
    let next = "";
    if (a.naechster_wechsel) {
      const d = new Date(a.naechster_wechsel);
      next = ` · nächster Wechsel ${HAA_DAYS[(d.getDay() + 6) % 7]} ${d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })}`;
    }
    const stoer = (a.ausgaenge_details || []).filter((o) => o.stoerung).length;

    const selector = groups.length
      ? `<div class="gsel">
          <ha-icon icon="mdi:folder-clock-outline"></ha-icon>
          <select data-group aria-label="Gruppe wählen">${groups
            .map((g) => `<option value="${haaEsc(g.id)}" ${g.id === sel ? "selected" : ""}>${haaEsc(g.name)}</option>`)
            .join("")}</select>
          <span class="gcount">${groups.length} ${groups.length === 1 ? "Gruppe" : "Gruppen"}</span>
          <button class="link small" data-nav="${cfg}"><ha-icon icon="mdi:plus"></ha-icon>Neue Gruppe</button>
        </div>`
      : "";

    const title = this._config.title || a.gruppe;
    this.shadowRoot.innerHTML = `
      <ha-card><div class="pad">
        ${selector}
        <div class="head">
          <div class="title" data-info="${haaEsc(sel)}"><ha-icon icon="mdi:timer-cog-outline"></ha-icon><span>${haaEsc(title)}</span>
            ${stoer ? `<span class="badge">${stoer} Störung${stoer > 1 ? "en" : ""}</span>` : ""}</div>
          <div class="pills">${this._pills(a.betriebsart_entitaet, groupMode, HAA_GROUP_MODES)}</div>
        </div>
        <div class="sub">Zeitplan ${a.zeitplan_soll ? "EIN" : "AUS"} – ${haaEsc(a.zeitplan_grund)}${next}${monthOff ? ' · <b class="warn">Monat nicht aktiv</b>' : ""}</div>
        <div class="legend"><span><i class="lg wt"></i>Werktag</span><span><i class="lg we"></i>Wochenende</span><span><i class="lg nw"></i>jetzt</span></div>
        <div class="week">${this._week(a, monthOff)}</div>
        <div class="sep"></div>
        <div class="outs">${this._outputs(a)}</div>
        <button class="toggle" data-action="settings" aria-expanded="${this._open}">
          <ha-icon icon="mdi:tune-variant"></ha-icon>Einstellungen dieser Gruppe<ha-icon class="chev" icon="${this._open ? "mdi:chevron-up" : "mdi:chevron-down"}"></ha-icon>
        </button>
        ${this._settings(a)}
      </div></ha-card>${this._style()}`;
  }

  _style() {
    return `<style>
      .pad{padding:16px}
      .gsel{display:flex;align-items:center;gap:8px;margin-bottom:14px;padding-bottom:12px;border-bottom:1px solid var(--divider-color);flex-wrap:wrap}
      .gsel ha-icon{--mdc-icon-size:20px;color:var(--secondary-text-color)}
      .gsel select{flex:1;min-width:160px;font:inherit;font-size:15px;font-weight:500;padding:8px 10px;border-radius:8px;
        border:1px solid var(--divider-color);background:var(--card-background-color,#fff);color:var(--primary-text-color)}
      .gcount{font-size:12px;color:var(--secondary-text-color)}
      .head{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
      .title{display:flex;align-items:center;gap:8px;font-size:16px;font-weight:500;cursor:pointer}
      .badge{font-size:11px;font-weight:500;padding:2px 8px;border-radius:999px;background:var(--error-color,#db4437);color:#fff}
      .pills,.opills,.chips{display:flex;gap:6px;flex-wrap:wrap}
      .pill,.chip{font:inherit;font-size:12px;padding:4px 10px;border-radius:999px;cursor:pointer;
        border:1px solid var(--divider-color);background:transparent;color:var(--secondary-text-color)}
      .pill.on,.chip.on{background:var(--primary-color);border-color:var(--primary-color);color:var(--text-primary-color,#fff)}
      .chip{min-width:44px}
      .sub{font-size:12px;color:var(--secondary-text-color);margin:8px 0 4px}
      .warn{color:var(--warning-color,#ff9800);font-weight:500}
      .legend{display:flex;gap:14px;font-size:11px;color:var(--secondary-text-color);margin:4px 0 8px}
      .lg{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:4px;vertical-align:-1px}
      .lg.wt,.seg.wt{background:#85B7EB}.lg.we,.seg.we{background:#5DCAA5}.lg.nw{background:var(--error-color,#db4437);width:3px}
      .row{display:grid;grid-template-columns:92px minmax(0,1fr);gap:8px;align-items:center;margin:4px 0}
      .day{font-size:12px;color:var(--secondary-text-color)}
      .row.today .day{color:var(--primary-text-color);font-weight:500}
      .row.free .bar{opacity:.45}
      .bar{position:relative;height:14px;background:var(--secondary-background-color,rgba(127,127,127,.15));border-radius:4px}
      .seg{position:absolute;top:0;bottom:0;border-radius:4px}.seg.off{opacity:.35}
      .now{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--error-color,#db4437)}
      .axis{display:flex;justify-content:space-between;font-size:11px;color:var(--secondary-text-color)}
      .sep{border-top:1px solid var(--divider-color);margin:12px 0 6px}
      .out{display:grid;grid-template-columns:minmax(0,160px) minmax(0,1fr) auto;gap:10px;align-items:center;padding:6px 0}
      .oname{display:flex;align-items:center;gap:6px;font-size:14px;cursor:pointer;min-width:0}
      .oname span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
      .oname ha-icon{--mdc-icon-size:18px;color:var(--secondary-text-color)}
      .ostate{display:flex;flex-direction:column;align-items:flex-end;font-size:13px;cursor:pointer;white-space:nowrap}
      .ostate .st{display:flex;align-items:center;font-weight:500}
      .ostate small{font-size:11px;color:var(--secondary-text-color)}
      .dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;background:#B4B2A9}
      .ostate.ein .dot{background:var(--success-color,#43a047)}
      .ostate.err{color:var(--error-color,#db4437)}.ostate.err .dot{background:var(--error-color,#db4437)}
      .toggle{display:flex;align-items:center;gap:8px;width:100%;margin-top:10px;padding:10px 0 4px;font:inherit;font-size:14px;
        background:none;border:none;border-top:1px solid var(--divider-color);color:var(--primary-text-color);cursor:pointer;text-align:left}
      .toggle ha-icon{--mdc-icon-size:18px;color:var(--secondary-text-color)}.toggle .chev{margin-left:auto}
      .settings{padding-top:6px}
      .sblock{margin:10px 0}
      .slabel{font-size:12px;font-weight:500;color:var(--secondary-text-color);margin-bottom:6px}
      .times{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:8px}
      .win{display:flex;align-items:center;gap:6px;font-size:13px}
      .win span:first-child{min-width:48px;color:var(--secondary-text-color)}
      .win input{font:inherit;font-size:14px;padding:6px 8px;border-radius:8px;border:1px solid var(--divider-color);
        background:var(--card-background-color,#fff);color:var(--primary-text-color);width:96px}
      .dash{color:var(--secondary-text-color)}
      .hint{font-size:11px;color:var(--secondary-text-color)}
      .links{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
      .link{display:inline-flex;align-items:center;gap:6px;font:inherit;font-size:13px;padding:6px 12px;border-radius:999px;cursor:pointer;
        border:1px solid var(--divider-color);background:transparent;color:var(--primary-color)}
      .link.small{font-size:12px;padding:4px 10px}
      .link ha-icon{--mdc-icon-size:16px}
      .msg{font-size:13px;color:var(--secondary-text-color);padding:6px 0;cursor:pointer}
      @media (max-width:520px){.out{grid-template-columns:1fr auto}.opills{grid-column:1/-1;order:3}}
    </style>`;
  }
}

if (!customElements.get("hand-auto-aus-card")) {
  customElements.define("hand-auto-aus-card", HandAutoAusCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "hand-auto-aus-card",
    name: "Hand Automatik Aus – Wochenplan",
    description: "Gruppe wählen, Wochen-Zeitleiste mit allen Steckdosen, Einstellungen direkt in der Karte.",
    preview: false,
  });
  console.info(`%c HAND-AUTO-AUS-CARD %c ${HAA_VERSION} `, "background:#185FA5;color:#fff", "");
}
