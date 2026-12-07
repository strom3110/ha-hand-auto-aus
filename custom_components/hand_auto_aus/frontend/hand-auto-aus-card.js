/* Hand Automatik Aus – Wochen-Zeitleiste mit Steckdosenzeilen
 * type: custom:hand-auto-aus-card
 * entity: binary_sensor.<gruppe>_..._soll   (Soll-Sensor der Gruppe)
 * title: optional
 */
const HAA_VERSION = "1.4.0";
const HAA_DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
const HAA_GROUP_MODES = [
  ["hand", "Hand Ein"],
  ["auto", "Automatik"],
  ["aus", "Aus"],
  ["manuell", "Manuell"],
];
const HAA_OUT_MODES = [
  ["gruppe", "Wie Gruppe"],
  ["hand", "Hand"],
  ["auto", "Auto"],
  ["aus", "Aus"],
  ["manuell", "Manuell"],
];
const HAA_MODE_TEXT = {
  gruppe: "Wie Gruppe", hand: "Hand Ein", auto: "Automatik", aus: "Aus", manuell: "Manuell",
};

const haaEsc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const haaHours = (t) => {
  const [h, m] = String(t).split(":").map(Number);
  return h + (m || 0) / 60;
};

class HandAutoAusCard extends HTMLElement {
  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error("Bitte 'entity' angeben: den Soll-Sensor der Gruppe (binary_sensor.…_soll).");
    }
    this._config = config;
    this._lastKey = null;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
    }
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const key = this._key();
    if (key !== this._lastKey) {
      this._lastKey = key;
      this._render();
    }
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
    return 9;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  static getStubConfig(hass) {
    const e = Object.keys(hass.states).find(
      (id) => id.startsWith("binary_sensor.") && hass.states[id].attributes.karte === 1
    );
    return { entity: e || "binary_sensor.steckdosen_zeitplan_gruppe_soll" };
  }

  _attrs() {
    const s = this._hass && this._hass.states[this._config.entity];
    return s ? s.attributes : null;
  }

  _key() {
    const a = this._attrs();
    if (!a) return "missing";
    const ids = [this._config.entity, a.betriebsart_entitaet];
    for (const o of a.ausgaenge_details || []) ids.push(o.modus_entitaet, o.rueckmeldung_entitaet);
    return ids
      .filter(Boolean)
      .map((id) => {
        const s = this._hass.states[id];
        return s ? s.state + (id === this._config.entity ? JSON.stringify(s.attributes) : "") : "-";
      })
      .join("|");
  }

  _onClick(ev) {
    const el = ev.composedPath().find((n) => n.dataset && (n.dataset.entity || n.dataset.info));
    if (!el) return;
    if (el.dataset.info) {
      this.dispatchEvent(
        new CustomEvent("hass-more-info", { detail: { entityId: el.dataset.info }, bubbles: true, composed: true })
      );
      return;
    }
    if (el.dataset.entity && el.dataset.option) {
      this._hass.callService("select", "select_option", {
        entity_id: el.dataset.entity,
        option: el.dataset.option,
      });
    }
  }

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
      .map(
        ([v, t]) =>
          `<button class="pill ${v === current ? "on" : ""}" data-entity="${haaEsc(entity)}" data-option="${v}">${t}</button>`
      )
      .join("");
  }

  _render() {
    if (!this.shadowRoot || !this._config) return;
    const a = this._attrs();
    if (!a || a.karte !== 1) {
      this.shadowRoot.innerHTML = `<ha-card><div class="msg">Entität <b>${haaEsc(
        this._config.entity
      )}</b> nicht gefunden oder keine Hand-Automatik-Aus-Gruppe.</div></ha-card>${this._style()}`;
      return;
    }
    const hass = this._hass;
    const now = new Date();
    const today = (now.getDay() + 6) % 7;
    const nowPos = ((now.getHours() + now.getMinutes() / 60) / 24) * 100;
    const groupMode = a.betriebsart_entitaet ? hass.states[a.betriebsart_entitaet]?.state : a.betriebsart;
    const title = this._config.title || a.gruppe || "Zeitplan";

    let next = "";
    if (a.naechster_wechsel) {
      const d = new Date(a.naechster_wechsel);
      next = ` · nächster Wechsel ${HAA_DAYS[(d.getDay() + 6) % 7]} ${d.toLocaleTimeString("de-DE", {
        hour: "2-digit",
        minute: "2-digit",
      })}`;
    }
    const zeitplan = `Zeitplan ${a.zeitplan_soll ? "EIN" : "AUS"} – ${haaEsc(a.zeitplan_grund)}${next}`;
    const monthOff = a.monate && !a.monate[now.getMonth()];

    let week = "";
    if (a.zeiten) {
      const wd = a.wochentage || [true, true, true, true, true, true, true];
      week = HAA_DAYS.map((name, d) => {
        const segs = this._segments(d, a.zeiten, wd)
          .map(
            ([s, e, we]) =>
              `<div class="seg ${we ? "we" : "wt"} ${monthOff ? "off" : ""}" style="left:${(s / 24) * 100}%;width:${
                ((e - s) / 24) * 100
              }%"></div>`
          )
          .join("");
        const nowLine = d === today ? `<div class="now" style="left:${nowPos}%"></div>` : "";
        return `<div class="row ${d === today ? "today" : ""} ${wd[d] ? "" : "free"}">
          <span class="day">${name}${d === today ? " · heute" : ""}${wd[d] ? "" : " · frei"}</span>
          <div class="bar">${segs}${nowLine}</div></div>`;
      }).join("");
      week += `<div class="row"><span></span><div class="axis"><span>0</span><span>6</span><span>12</span><span>18</span><span>24</span></div></div>`;
    } else if (a.zeitplan_helfer) {
      week = `<div class="msg" data-info="${haaEsc(a.zeitplan_helfer)}">Schaltzeiten kommen aus dem Zeitplan-Helfer ${haaEsc(
        a.zeitplan_helfer
      )} – antippen zum Öffnen.</div>`;
    }

    const outs = (a.ausgaenge_details || [])
      .map((o) => {
        const fb = o.rueckmeldung_entitaet ? hass.states[o.rueckmeldung_entitaet] : null;
        const ist = fb ? fb.state : null;
        const mode = o.modus_entitaet ? hass.states[o.modus_entitaet]?.state ?? o.modus : o.modus;
        let cls = "aus", txt = "aus";
        if (o.stoerung) {
          cls = "err";
          txt = "Störung";
        } else if ((ist ?? (o.soll ? "on" : "off")) === "on") {
          cls = "ein";
          txt = "ein";
        }
        const detail = `Soll ${o.soll === null ? "–" : o.soll ? "ein" : "aus"}${
          ist ? ` · Ist ${ist === "on" ? "ein" : ist === "off" ? "aus" : ist}` : ""
        }${mode === "gruppe" ? ` · ${HAA_MODE_TEXT[o.wirksam] || o.wirksam}` : ""}`;
        return `<div class="out">
          <div class="oname" data-info="${haaEsc(o.soll_entitaet || "")}">
            <ha-icon icon="mdi:power-socket-de"></ha-icon><span>${haaEsc(o.name)}</span>
          </div>
          <div class="opills">${this._pills(o.modus_entitaet, mode, HAA_OUT_MODES)}</div>
          <div class="ostate ${cls}" data-info="${haaEsc(o.rueckmeldung_entitaet || o.soll_entitaet || "")}">
            <span class="st"><span class="dot"></span>${txt}</span><small>${detail}</small>
          </div>
        </div>`;
      })
      .join("");

    this.shadowRoot.innerHTML = `
      <ha-card>
        <div class="head">
          <div class="title" data-info="${haaEsc(this._config.entity)}">
            <ha-icon icon="mdi:timer-cog-outline"></ha-icon><span>${haaEsc(title)}</span>
          </div>
          <div class="pills">${this._pills(a.betriebsart_entitaet, groupMode, HAA_GROUP_MODES)}</div>
        </div>
        <div class="sub">${zeitplan}${monthOff ? ' · <b class="warn">Monat nicht aktiv</b>' : ""}</div>
        <div class="legend"><span><i class="lg wt"></i>Werktag</span><span><i class="lg we"></i>Wochenende</span><span><i class="lg nw"></i>jetzt</span></div>
        <div class="week">${week}</div>
        <div class="sep"></div>
        <div class="outs">${outs || '<div class="msg">Noch kein Ausgang – an der Integration „Ausgang hinzufügen“.</div>'}</div>
      </ha-card>${this._style()}`;
  }

  _style() {
    return `<style>
      ha-card{padding:16px}
      .head{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
      .title{display:flex;align-items:center;gap:8px;font-size:16px;font-weight:500;cursor:pointer}
      .pills,.opills{display:flex;gap:6px;flex-wrap:wrap}
      .pill{font:inherit;font-size:12px;padding:4px 10px;border-radius:999px;cursor:pointer;
        border:1px solid var(--divider-color);background:transparent;color:var(--secondary-text-color)}
      .pill.on{background:var(--primary-color);border-color:var(--primary-color);color:var(--text-primary-color,#fff)}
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
      .seg{position:absolute;top:0;bottom:0;border-radius:4px}
      .seg.off{opacity:.35}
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
    description: "Wochen-Zeitleiste der Gruppe mit allen Steckdosen, Modus und Rückmeldung.",
    preview: false,
  });
  console.info(`%c HAND-AUTO-AUS-CARD %c ${HAA_VERSION} `, "background:#185FA5;color:#fff", "");
}
