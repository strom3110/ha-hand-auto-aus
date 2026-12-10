/* Hand Automatik Aus – Wochenplan-Karte
 *
 *   type: custom:hand-auto-aus-card
 *   # ohne entity: Dropdown mit allen Gruppen
 *   entity: binary_sensor.<gruppe>_..._soll   # optional: feste Gruppe, kein Dropdown
 *   title: Steckdosen                        # optional
 *   einstellungen: true                      # optional: Einstellungen aufgeklappt starten
 *   ansicht: kalender                        # optional: Reiter beim Öffnen (kalender, uebersicht, protokoll, "")
 */
const HAA_VERSION = "1.7.0b1";
const HAA_DOMAIN = "hand_auto_aus";
// Öffnet den Einrichtungs-Assistenten für eine neue Gruppe direkt
const HAA_WIZARD = `/config/integrations/dashboard/add?domain=${HAA_DOMAIN}`;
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
const haaDate = (iso) => (iso ? new Date(iso + "T12:00:00").toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" }) : "–");
const haaIso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
// Darf der angemeldete Benutzer die Gruppe ändern? (Admins immer, leere Liste = alle)
const haaCan = (hass, a) => {
  const list = (a && a.erlaubte_benutzer) || [];
  return !list.length || !!(hass.user && (hass.user.is_admin || list.includes(hass.user.id)));
};
// Alle Gruppen (Soll-Sensoren mit Kartendaten)
const haaGroups = (hass) =>
  Object.keys(hass.states)
    .filter((id) => id.startsWith("binary_sensor.") && hass.states[id].attributes.karte === 1)
    .map((id) => ({ id, name: hass.states[id].attributes.gruppe || id, a: hass.states[id].attributes }))
    .sort((a, b) => a.name.localeCompare(b.name, "de"));
const haaStored = () => {
  try {
    return window.localStorage.getItem(HAA_STORE);
  } catch (e) {
    return null;
  }
};
const haaStore = (v) => {
  try {
    window.localStorage.setItem(HAA_STORE, v);
  } catch (e) {
    /* Speicher nicht verfügbar */
  }
};
const haaCall = (el, hass, service, data) =>
  hass.callService(HAA_DOMAIN, service, data).catch((err) => {
    // Fehlermeldung (z. B. keine Berechtigung) als Hinweis zeigen
    const msg = (err && err.message) || String(err);
    el.dispatchEvent(new CustomEvent("hass-notification", { detail: { message: msg }, bubbles: true, composed: true }));
  });

class HandAutoAusCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._open = !!this._config.einstellungen;
    // Reiter unter den Steckdosen: kalender, uebersicht, protokoll oder keiner
    const start = this._config.ansicht !== undefined ? this._config.ansicht : this._config.kalender === false ? "" : "kalender";
    if (this._tab === undefined) this._tab = start || null;
    this._typen = this._typen || new Set(HAA_TYPEN.map((t) => t[0]));
    this._logN = this._logN || 50;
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
    this._logTimer = setInterval(() => this._pollLog(), 10000);
    this._timer = setInterval(() => {
      if (!this._hass) return;
      this._lastKey = null;
      this.hass = this._hass;
    }, 60000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    clearInterval(this._logTimer);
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
    return haaGroups(this._hass);
  }

  _selected(groups) {
    if (this._config.entity) return this._config.entity;
    const ids = groups.map((g) => g.id);
    if (this._sel && ids.includes(this._sel)) return this._sel;
    const stored = haaStored();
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
      this._tab,
      this._kalSeq || 0,
      this._logSeq || 0,
      this._tab === "uebersicht" ? groups.map((g) => JSON.stringify(g.a)).join() + haaUebKey(this._hass, groups) : "",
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
    if (el.disabled) return;
    if (d.info) {
      this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: d.info }, bubbles: true, composed: true }));
    } else if (d.entity && d.option) {
      this._hass.callService("select", "select_option", { entity_id: d.entity, option: d.option }).catch(() => {});
    } else if (d.toggle) {
      this._hass.callService("switch", "toggle", { entity_id: d.toggle }).catch(() => {});
    } else if (d.resume) {
      haaCall(this, this._hass, "fortsetzen", { eintrag_id: d.resume });
    } else if (d.unskip) {
      haaCall(this, this._hass, "tag_auslassen", { eintrag_id: d.eintrag, datum: d.unskip, aktion: "entfernen" });
    } else if (d.clear) {
      haaCall(this, this._hass, "wiederholung_setzen", { eintrag_id: d.eintrag, [d.clear]: "" });
    } else if (d.action === "settings") {
      this._open = !this._open;
      this._refresh();
    } else if (d.tab) {
      this._tab = this._tab === d.tab ? null : d.tab;
      this._logKey = null;
      this._refresh();
    } else if (d.typ) {
      if (this._typen.has(d.typ)) this._typen.delete(d.typ);
      else this._typen.add(d.typ);
      this._logSeq = (this._logSeq || 0) + 1;
      this._refresh();
    } else if (d.more) {
      this._logN = Math.min(1000, this._logN + 100);
      this._logKey = null;
      this._refresh();
    } else if (d.logall !== undefined) {
      this._logAll = !this._logAll;
      this._logKey = null;
      this._refresh();
    } else if (d.kalnav !== undefined) {
      this._month = haaMonthMove(this._month || haaThisMonth(), d.kalnav);
      this._kalKey = null;
      this._refresh();
    } else if (d.day) {
      if (this._kal && this._kal.darf_aendern)
        haaCall(this, this._hass, "tag_auslassen", { eintrag_id: this._kal.entryId, datum: d.day, aktion: "umschalten" });
    } else if (d.nav) {
      window.history.pushState(null, "", d.nav);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }
  }

  _onChange(ev) {
    const el = ev.target;
    if (el.dataset.group !== undefined) {
      this._sel = el.value;
      haaStore(el.value);
      el.blur();
      this._lastKey = null;
      this._render(); // sofort die gewählte Gruppe zeigen
      return;
    } else if (el.dataset.time) {
      return; // Zeit wird erst beim Verlassen des Feldes übernommen (_onLeave)
    } else if (el.dataset.wdh) {
      const key = el.dataset.wdh;
      let val = el.value;
      if (key === "intervall") val = Math.max(1, Math.min(52, parseInt(val, 10) || 1));
      if (key === "startwoche" && !val) return;
      haaCall(this, this._hass, "wiederholung_setzen", { eintrag_id: el.dataset.eintrag, [key]: val });
      el.blur();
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
      .map(([v, t]) => `<button class="pill ${v === current ? "on" : ""}" ${this._can ? "" : "disabled"} data-entity="${haaEsc(entity)}" data-option="${v}">${t}</button>`)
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
                <input type="time" step="60" ${this._can ? "" : "disabled"} value="${haaHM(vals[i][0])}" data-time="${haaEsc(ze[`${prefix}zeit_${i + 1}_ein`])}" aria-label="${label} Zeit ${i + 1} Ein">
                <span class="dash">–</span>
                <input type="time" step="60" ${this._can ? "" : "disabled"} value="${haaHM(vals[i][1])}" data-time="${haaEsc(ze[`${prefix}zeit_${i + 1}_aus`])}" aria-label="${label} Zeit ${i + 1} Aus">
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
          (n, i) => `<button class="chip ${a.wochentage[i] ? "on" : ""}" ${this._can ? "" : "disabled"} data-toggle="${haaEsc(a.wochentag_entitaeten[i])}">${n}</button>`
        ).join("")}</div></div>`
      );
    }
    if (a.monat_entitaeten) {
      parts.push(
        `<div class="sblock"><div class="slabel">Monate</div><div class="chips">${HAA_MONTHS.map(
          (n, i) => `<button class="chip ${a.monate[i] ? "on" : ""}" ${this._can ? "" : "disabled"} data-toggle="${haaEsc(a.monat_entitaeten[i])}">${n}</button>`
        ).join("")}</div></div>`
      );
    }
    parts.push(this._repeat(a));
    const entryCfg = `/config/integrations/integration/${HAA_DOMAIN}#config_entry=${encodeURIComponent(a.eintrag_id || "")}`;
    parts.push(`<div class="links">
      <button class="link" data-nav="${entryCfg}" title="Auf der Integrationsseite bei der Gruppe „Steckdose hinzufügen“ wählen"><ha-icon icon="mdi:plus"></ha-icon>Steckdose hinzufügen</button>
      <button class="link" data-nav="${entryCfg}" title="Auf der Integrationsseite bei der Gruppe „Konfigurieren“ wählen"><ha-icon icon="mdi:cog-outline"></ha-icon>Kalender, Rückmeldung, Rechte</button>
    </div>`);
    return `<div class="settings">${parts.join("")}</div>`;
  }

  _repeat(a) {
    const w = a.wiederholung || { intervall: 1, ausnahmen: [] };
    const id = haaEsc(a.eintrag_id);
    const dis = this._can ? "" : "disabled";
    const today = haaIso(new Date());
    const skips = (w.ausnahmen || []).filter((d) => d >= today);
    const dateField = (key, label, val) => `
      <label class="fld"><span>${label}</span>
        <input type="date" ${dis} value="${haaEsc(val || "")}" data-wdh="${key}" data-eintrag="${id}">
        ${val && this._can ? `<button class="x" data-clear="${key}" data-eintrag="${id}" title="${label} löschen">×</button>` : ""}
      </label>`;
    return `<div class="sblock"><div class="slabel">Wiederholung und Gültigkeit</div>
      <div class="wdh">
        <label class="fld"><span>Alle</span>
          <input type="number" min="1" max="52" ${dis} value="${w.intervall || 1}" data-wdh="intervall" data-eintrag="${id}" class="num"><span>Woche(n)</span></label>
        ${(w.intervall || 1) > 1 ? dateField("startwoche", "Startwoche", w.referenz) : ""}
        ${dateField("gueltig_ab", "Gültig ab", w.ab)}
        ${dateField("gueltig_bis", "Gültig bis", w.bis)}
      </div>
      <div class="slabel" style="margin-top:10px">Ausgelassene Tage</div>
      <div class="chips">${
        skips.length
          ? skips.map((d) => `<button class="chip on" ${dis} data-unskip="${d}" data-eintrag="${id}" title="wieder freigeben">${haaDate(d)} ×</button>`).join("")
          : '<span class="hint">Keine. Tage im Kalender antippen, um sie auszulassen.</span>'
      }</div>
      ${a.heute_grund ? `<div class="hint">Heute: ${haaEsc(a.heute_grund)}</div>` : ""}
    </div>`;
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
      }</div><button class="link" data-nav="${HAA_WIZARD}"><ha-icon icon="mdi:plus"></ha-icon>Erste Gruppe anlegen (Assistent)</button></div></ha-card>${this._style()}`;
      return;
    }

    const a = s.attributes;
    this._can = haaCan(this._hass, a);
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
          <button class="link small" data-nav="${HAA_WIZARD}" title="Assistent: Name, Zeiten, erste Steckdose"><ha-icon icon="mdi:plus"></ha-icon>Neue Gruppe</button>
        </div>`
      : "";

    const title = this._config.title || a.gruppe;
    const oldList = this.shadowRoot.querySelector(".l-list");
    const listTop = oldList ? oldList.scrollTop : 0;
    this.shadowRoot.innerHTML = `
      <ha-card><div class="pad">
        ${selector}
        <div class="head">
          <div class="title" data-info="${haaEsc(sel)}"><ha-icon icon="mdi:timer-cog-outline"></ha-icon><span>${haaEsc(title)}</span>
            ${stoer ? `<span class="badge">${stoer} Störung${stoer > 1 ? "en" : ""}</span>` : ""}</div>
          <div class="pills">${this._pills(a.betriebsart_entitaet, groupMode, HAA_GROUP_MODES)}</div>
        </div>
        ${a.angehalten ? `<div class="halt"><ha-icon icon="mdi:alert-octagon"></ha-icon><span>Ausführung angehalten nach ${a.fehler_in_folge || "mehreren"} Fehlern in Folge – HA schaltet nicht.</span>
          <button class="link" ${this._can ? "" : "disabled"} data-resume="${haaEsc(a.eintrag_id)}"><ha-icon icon="mdi:play"></ha-icon>Fortsetzen</button></div>` : ""}
        ${this._can ? "" : '<div class="ro"><ha-icon icon="mdi:eye-outline"></ha-icon>Nur Ansicht – du darfst diese Gruppe nicht ändern.</div>'}
        <div class="sub">Zeitplan ${a.zeitplan_soll ? "EIN" : "AUS"} – ${haaEsc(a.zeitplan_grund)}${next}${monthOff ? ' · <b class="warn">Monat nicht aktiv</b>' : ""}</div>
        <div class="legend"><span><i class="lg wt"></i>Werktag</span><span><i class="lg we"></i>Wochenende</span><span><i class="lg nw"></i>jetzt</span></div>
        <div class="week">${this._week(a, monthOff)}</div>
        <div class="sep"></div>
        <div class="outs">${this._outputs(a)}</div>
        <div class="tabs" role="tablist">${[
          ["kalender", "Kalender", "mdi:calendar-month-outline"],
          ["uebersicht", "Übersicht", "mdi:view-list-outline"],
          ["protokoll", "Protokoll", "mdi:history"],
        ]
          .map(([k, n, i]) => `<button class="tab ${this._tab === k ? "on" : ""}" role="tab" aria-selected="${this._tab === k}" data-tab="${k}"><ha-icon icon="${i}"></ha-icon>${n}</button>`)
          .join("")}</div>
        ${this._tab === "kalender" ? `<div class="kal">${haaKalBody(this._kalFor(a), this._month)}</div>` : ""}
        ${this._tab === "uebersicht" ? `<div class="kal">${haaUebBody(this._hass, this._groups())}</div>` : ""}
        ${this._tab === "protokoll" ? `<div class="kal">${haaLogBody(this._logFor(a), this._typen, this._logN,
          `<button class="l-chip ${this._logAll ? "on" : ""}" data-logall="1">Alle Gruppen</button><span class="l-sep"></span>`)}</div>` : ""}
        <button class="toggle" data-action="settings" aria-expanded="${this._open}">
          <ha-icon icon="mdi:tune-variant"></ha-icon>Einstellungen dieser Gruppe<ha-icon class="chev" icon="${this._open ? "mdi:chevron-up" : "mdi:chevron-down"}"></ha-icon>
        </button>
        ${this._settings(a)}
      </div></ha-card>${this._style()}`;
    const newList = this.shadowRoot.querySelector(".l-list");
    if (newList) newList.scrollTop = listTop;
  }

  // Protokoll der gewählten Gruppe (oder aller) laden, alle 10 s auf Neues prüfen
  _logFor(a) {
    const entryId = this._logAll ? null : a.eintrag_id;
    const key = `${entryId}|${this._logN}`;
    if (key !== this._logKey) {
      this._logKey = key;
      if (!this._log || this._log.scope !== key) this._log = null;
      const req = (this._logReq = (this._logReq || 0) + 1);
      haaLogLoad(this._hass, entryId, this._logN).then((data) => {
        if (req !== this._logReq) return;
        this._log = { ...data, scope: key };
        this._logSeq = (this._logSeq || 0) + 1;
        this._refresh();
      });
    }
    return this._log;
  }

  async _pollLog() {
    if (this._tab !== "protokoll" || !this._log || this._log.fehler || !this._hass) return;
    const s = this._hass.states[this._selected(this._config.entity ? [] : this._groups())];
    const res = await haaLogLoad(this._hass, this._logAll ? null : s && s.attributes.eintrag_id, 1);
    if (!res.fehler && res.seq !== this._log.seq) {
      this._logKey = null;
      this._refresh();
    }
  }

  // Kalenderdaten der gewählten Gruppe laden (bei Gruppen-, Monats- oder Einstellungswechsel)
  _kalFor(a) {
    if (!this._month) this._month = haaThisMonth();
    const key = [a.eintrag_id, haaIso(this._month), JSON.stringify([a.wiederholung, a.zeiten, a.wochentage, a.monate, a.angehalten, a.erlaubte_benutzer])].join("|");
    if (key !== this._kalKey) {
      this._kalKey = key;
      const keep = this._kal && this._kal.entryId === a.eintrag_id && this._kalMonth === haaIso(this._month);
      if (!keep) this._kal = null;
      const req = (this._kalReq = (this._kalReq || 0) + 1);
      const month = this._month;
      haaKalLoad(this._hass, a.eintrag_id, month).then((data) => {
        if (req !== this._kalReq) return;
        this._kal = data;
        this._kalMonth = haaIso(month);
        this._kalSeq = (this._kalSeq || 0) + 1;
        this._refresh();
      });
    }
    return this._kal && this._kal.entryId === a.eintrag_id ? this._kal : null;
  }

  _style() {
    return `<style>${HAA_KAL_STYLE}${HAA_UEB_STYLE}${haaLogStyle(this._config.hoehe || 360)}
      .kal{margin:4px 0 8px}
      .tabs{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0 8px}
      .tab{font:inherit;font-size:13px;display:flex;align-items:center;gap:6px;padding:6px 12px;border-radius:999px;cursor:pointer;
        border:1px solid var(--divider-color);background:transparent;color:var(--primary-text-color)}
      .tab ha-icon{--mdc-icon-size:16px;color:var(--secondary-text-color)}
      .tab.on{background:var(--primary-color);border-color:var(--primary-color);color:var(--text-primary-color,#fff)}
      .tab.on ha-icon{color:inherit}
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
      button[disabled],input[disabled]{opacity:.5;cursor:default}
      .halt{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0 4px;padding:8px 10px;border-radius:8px;font-size:13px;
        background:rgba(219,68,55,.12);color:var(--error-color,#db4437)}
      .halt span{flex:1;min-width:180px}.halt .link{color:var(--error-color,#db4437);border-color:var(--error-color,#db4437)}
      .ro{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--secondary-text-color);margin-top:8px}
      .ro ha-icon{--mdc-icon-size:16px}
      .wdh{display:flex;gap:10px 16px;flex-wrap:wrap;align-items:center}
      .fld{display:flex;align-items:center;gap:6px;font-size:13px;color:var(--secondary-text-color)}
      .fld input{font:inherit;font-size:14px;padding:6px 8px;border-radius:8px;border:1px solid var(--divider-color);
        background:var(--card-background-color,#fff);color:var(--primary-text-color)}
      .fld input.num{width:64px}
      .x{font:inherit;border:none;background:none;color:var(--secondary-text-color);cursor:pointer;font-size:16px;padding:0 4px}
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

/* ===========================================================================
 * Zusatzkarten (gleiche Datei, werden mit der Integration geladen)
 *   type: custom:hand-auto-aus-kalender-card   # Monatskalender, Tage auslassen
 *   type: custom:hand-auto-aus-uebersicht-card # alle Gruppen und Steckdosen
 *   type: custom:hand-auto-aus-protokoll-card  # Ausführungsprotokoll
 * ======================================================================== */
const HAA_BASE_STYLE = `
  .pad{padding:16px}
  .hdr{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px}
  .hdr ha-icon{--mdc-icon-size:20px;color:var(--secondary-text-color)}
  .ttl{font-size:16px;font-weight:500;flex:1}
  select,.nav{font:inherit;font-size:14px;padding:6px 10px;border-radius:8px;border:1px solid var(--divider-color);
    background:var(--card-background-color,#fff);color:var(--primary-text-color)}
  .nav{cursor:pointer;padding:4px 10px}
  .msg{font-size:13px;color:var(--secondary-text-color);padding:6px 0}
  .chip{font:inherit;font-size:12px;padding:4px 10px;border-radius:999px;cursor:pointer;border:1px solid var(--divider-color);
    background:transparent;color:var(--secondary-text-color)}
  .chip.on{background:var(--primary-color);border-color:var(--primary-color);color:var(--text-primary-color,#fff)}
  button[disabled]{opacity:.5;cursor:default}
`;

class HaaBaseCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._lastKey = null;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => this._click(ev));
      this.shadowRoot.addEventListener("change", (ev) => this._change(ev));
    }
    if (this._hass) this._update(true);
  }
  set hass(hass) {
    this._hass = hass;
    this._update(false);
  }
  getCardSize() {
    return 6;
  }
  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }
  static getStubConfig() {
    return {};
  }
  _groupSelect(groups, sel, withAll) {
    if (this._config.entity) return "";
    return `<select data-group aria-label="Gruppe wählen">${withAll ? `<option value="" ${sel ? "" : "selected"}>Alle Gruppen</option>` : ""}${groups
      .map((g) => `<option value="${haaEsc(g.id)}" ${g.id === sel ? "selected" : ""}>${haaEsc(g.name)}</option>`)
      .join("")}</select>`;
  }
  _pick(groups) {
    if (this._config.entity) return this._config.entity;
    const ids = groups.map((g) => g.id);
    if (this._sel !== undefined && (this._sel === "" || ids.includes(this._sel))) return this._sel;
    const st = haaStored();
    return st && ids.includes(st) ? st : ids[0];
  }
  _el(ev) {
    return ev.composedPath().find((n) => n.dataset && Object.keys(n.dataset).length);
  }
  _info(id) {
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: id }, bubbles: true, composed: true }));
  }
}

// --------------------------------------------------------------------- Kalender
// Gemeinsame Teile: Hauptkarte (aufklappbarer Bereich) und eigene Kalender-Karte
const HAA_KAL_STYLE = `
  .mnav{display:flex;align-items:center;gap:6px;margin-bottom:8px}.mname{flex:1;font-weight:500;font-size:14px;text-transform:capitalize}
  .kgrid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px}
  .kwd{font-size:11px;color:var(--secondary-text-color);text-align:center}
  .kday{font:inherit;display:flex;flex-direction:column;gap:2px;padding:6px 4px 5px;border-radius:8px;cursor:pointer;
    border:1px solid var(--divider-color);background:transparent;color:var(--primary-text-color);min-height:46px;gap:4px;line-height:1.2}
  .kday[disabled]{opacity:1;cursor:default}
  .kday .knum{font-size:13px;text-align:left}
  .ktl{position:relative;height:6px;border-radius:3px;background:var(--secondary-background-color,rgba(127,127,127,.15))}
  .ktl i{position:absolute;top:0;bottom:0;border-radius:3px;background:#5DCAA5}
  .kday.other{opacity:.45}.kday.today{border-color:var(--primary-color);border-width:2px;padding:5px 3px 4px}
  .kday.off .knum{color:var(--secondary-text-color)}.kday.off .ktl i{background:#B4B2A9}
  .kday.skip{background:rgba(219,68,55,.1)}.kday.skip .knum{text-decoration:line-through;color:var(--error-color,#db4437)}
  .klegend{display:flex;gap:12px;flex-wrap:wrap;font-size:11px;color:var(--secondary-text-color);margin:8px 0 2px}
  .klg{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:4px;vertical-align:-1px}
  .klg.on{background:#5DCAA5}.klg.sk{background:rgba(219,68,55,.45)}.klg.of{background:#B4B2A9}
  .kinfo{font-size:12px;color:var(--secondary-text-color);margin-top:2px}
  .nav{font:inherit;font-size:12px;cursor:pointer;padding:2px 9px;border-radius:8px;border:1px solid var(--divider-color);
    background:var(--card-background-color,#fff);color:var(--primary-text-color)}
  .err{color:var(--error-color,#db4437)}
`;
const haaMonthStart = (m) => {
  const start = new Date(m);
  start.setDate(1 - ((m.getDay() + 6) % 7)); // Montag der ersten Woche
  return start;
};
const haaKalLoad = async (hass, entryId, month) => {
  try {
    const res = await hass.callWS({ type: `${HAA_DOMAIN}/kalender`, eintrag_id: entryId, start: haaIso(haaMonthStart(month)), tage: 42 });
    return { ...res, entryId };
  } catch (e) {
    return { fehler: (e && e.message) || String(e) };
  }
};
const haaKalBody = (D, month) => {
  if (!D) return '<div class="kinfo">Lade …</div>';
  if (D.fehler) return `<div class="kinfo">Fehler: ${haaEsc(D.fehler)}</div>`;
  const today = haaIso(new Date());
  const cells = D.tage
    .map((t) => {
      const dt = new Date(t.datum + "T12:00:00");
      let cls = "kday";
      let tip = "";
      if (!t.monat_aktiv) {
        cls += " off";
        tip = "Monat nicht aktiv";
      } else if (t.ausnahme) {
        cls += " skip";
        tip = "ausgelassen – antippen zum Freigeben";
      } else if (t.grund) {
        cls += " off";
        tip = t.grund;
      } else tip = D.darf_aendern ? "antippen zum Auslassen" : "";
      if (dt.getMonth() !== month.getMonth()) cls += " other";
      if (t.datum === today) cls += " today";
      const bars = (t.fenster || [])
        .map(([x, y]) => `<i style="left:${(x / 24) * 100}%;width:${((y - x) / 24) * 100}%"></i>`)
        .join("");
      return `<button class="${cls}" data-day="${t.datum}" title="${haaEsc(dt.toLocaleDateString("de-DE") + (tip ? " – " + tip : ""))}" ${D.darf_aendern ? "" : "disabled"}>
        <span class="knum">${dt.getDate()}</span><span class="ktl">${t.monat_aktiv ? bars : ""}</span></button>`;
    })
    .join("");
  const w = D.wiederholung || {};
  const info = [
    (w.intervall || 1) > 1 ? `alle ${w.intervall} Wochen ab ${haaDate(w.referenz)}` : "jede Woche",
    w.ab ? `gültig ab ${haaDate(w.ab)}` : "",
    w.bis ? `bis ${haaDate(w.bis)}` : "",
  ].filter(Boolean).join(" · ");
  return `<div class="mnav"><button class="nav" data-kalnav="-1" aria-label="Vormonat">‹</button>
      <span class="mname">${month.toLocaleDateString("de-DE", { month: "long", year: "numeric" })}</span>
      <button class="nav" data-kalnav="0">Heute</button><button class="nav" data-kalnav="1" aria-label="Nächster Monat">›</button></div>
    <div class="kgrid">${HAA_DAYS.map((d) => `<span class="kwd">${d}</span>`).join("")}${cells}</div>
    <div class="klegend"><span><i class="klg on"></i>Einschaltzeit</span><span><i class="klg sk"></i>ausgelassen</span><span><i class="klg of"></i>gesperrt</span></div>
    <div class="kinfo">${haaEsc(info)}${D.angehalten ? ' · <b class="err">angehalten</b>' : ""}${
      D.darf_aendern ? " · Tag antippen = auslassen / freigeben" : " · nur Ansicht"
    }</div>`;
};
const haaThisMonth = () => new Date(new Date().getFullYear(), new Date().getMonth(), 1);
const haaMonthMove = (m, step) => (Number(step) === 0 ? haaThisMonth() : new Date(m.getFullYear(), m.getMonth() + Number(step), 1));

class HaaKalenderCard extends HaaBaseCard {
  _update(force) {
    if (!this._config || !this._hass) return;
    const groups = haaGroups(this._hass);
    const sel = this._pick(groups);
    const s = sel && this._hass.states[sel];
    if (!this._month) this._month = haaThisMonth();
    const key = [sel, haaIso(this._month), s && JSON.stringify(s.attributes), groups.map((g) => g.id).join()].join("|");
    if (!force && key === this._lastKey) return;
    this._lastKey = key;
    this._groups = groups;
    this._selId = sel;
    if (!s) {
      this._data = null;
      this._render();
      return;
    }
    this._load(s.attributes.eintrag_id);
  }
  async _load(entryId) {
    const req = (this._req = (this._req || 0) + 1);
    const data = await haaKalLoad(this._hass, entryId, this._month);
    if (req !== this._req) return;
    this._data = data;
    this._render();
  }
  _click(ev) {
    const el = this._el(ev);
    if (!el || el.disabled) return;
    const d = el.dataset;
    if (d.kalnav !== undefined) {
      this._month = haaMonthMove(this._month, d.kalnav);
      this._update(true);
    } else if (d.day && this._data && this._data.darf_aendern) {
      haaCall(this, this._hass, "tag_auslassen", { eintrag_id: this._data.entryId, datum: d.day, aktion: "umschalten" });
    }
  }
  _change(ev) {
    if (ev.target.dataset.group !== undefined) {
      this._sel = ev.target.value;
      haaStore(ev.target.value);
      this._update(true);
    }
  }
  _render() {
    const head = `<div class="hdr"><ha-icon icon="mdi:calendar-month-outline"></ha-icon>
      <span class="ttl">${haaEsc(this._config.title || "Kalender")}</span>${this._groupSelect(this._groups || [], this._selId, false)}</div>`;
    const body = this._selId ? haaKalBody(this._data, this._month) : '<div class="msg">Noch keine Gruppe vorhanden.</div>';
    this.shadowRoot.innerHTML = `<ha-card><div class="pad">${head}${body}</div></ha-card><style>${HAA_BASE_STYLE}${HAA_KAL_STYLE}</style>`;
  }
}

// -------------------------------------------------------------------- Übersicht
// Übersicht und Protokoll: gemeinsame Teile für Hauptkarte (Reiter) und eigene Karten
const HAA_UEB_STYLE = `
  .u-grp{padding:8px 0;border-top:1px solid var(--divider-color)}.u-grp:first-child{border-top:none;padding-top:0}
  .u-gh{display:flex;align-items:center;gap:6px;flex-wrap:wrap;cursor:pointer}
  .u-gname{font-weight:500;font-size:14px}.u-gm{margin-left:auto;font-size:13px;font-weight:500}
  .u-tag{font-size:11px;padding:1px 8px;border-radius:999px;border:1px solid var(--divider-color);color:var(--secondary-text-color)}
  .u-tag.err{background:var(--error-color,#db4437);border-color:var(--error-color,#db4437);color:#fff}
  .u-sub{font-size:12px;color:var(--secondary-text-color);margin:3px 0 4px}
  .u-row{display:grid;grid-template-columns:minmax(0,1fr) auto 70px;gap:10px;align-items:center;padding:3px 0 3px 6px;cursor:pointer;font-size:13px}
  .u-name{display:flex;align-items:center;gap:6px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .u-name ha-icon{--mdc-icon-size:16px;color:var(--secondary-text-color)}
  .u-mode{font-size:12px;color:var(--secondary-text-color)}
  .u-st{display:flex;align-items:center;justify-content:flex-end;font-weight:500;font-size:13px}
  .u-dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;background:#B4B2A9}
  .u-st.ein .u-dot{background:var(--success-color,#43a047)}.u-st.err{color:var(--error-color,#db4437)}.u-st.err .u-dot{background:var(--error-color,#db4437)}
  .u-head{font-size:12px;color:var(--secondary-text-color);margin-bottom:6px}
`;
const haaFmtNext = (iso) => {
  if (!iso) return "–";
  const d = new Date(iso);
  return `${HAA_DAYS[(d.getDay() + 6) % 7]} ${d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })} ${d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })}`;
};
const haaUebKey = (hass, groups) => {
  const ids = [];
  for (const g of groups) for (const o of g.a.ausgaenge_details || []) ids.push(o.rueckmeldung_entitaet, o.modus_entitaet);
  ids.push(...groups.map((g) => g.a.betriebsart_entitaet));
  return ids.map((i) => (i && hass.states[i] ? hass.states[i].state : "")).join();
};
const haaUebBody = (hass, groups) => {
  const rows = groups
    .map((g) => {
      const a = g.a;
      const mode = (a.betriebsart_entitaet && hass.states[a.betriebsart_entitaet]?.state) || a.betriebsart;
      const flags = [
        a.angehalten ? '<span class="u-tag err">angehalten</span>' : "",
        (a.ausgaenge_details || []).some((o) => o.stoerung) ? '<span class="u-tag err">Störung</span>' : "",
        (a.wiederholung?.intervall || 1) > 1 ? `<span class="u-tag">alle ${a.wiederholung.intervall} Wo.</span>` : "",
        haaCan(hass, a) ? "" : '<span class="u-tag">nur Ansicht</span>',
      ].join("");
      const outs = (a.ausgaenge_details || [])
        .map((o) => {
          const fb = o.rueckmeldung_entitaet ? hass.states[o.rueckmeldung_entitaet] : null;
          const ist = fb ? fb.state : null;
          const on = (ist ?? (o.soll ? "on" : "off")) === "on";
          const cls = o.stoerung ? "err" : on ? "ein" : "aus";
          return `<div class="u-row" data-info="${haaEsc(o.soll_entitaet || "")}">
            <span class="u-name"><ha-icon icon="mdi:power-socket-de"></ha-icon>${haaEsc(o.name)}</span>
            <span class="u-mode">${haaEsc(HAA_MODE_TEXT[o.modus] || o.modus)}${o.modus === "gruppe" ? "" : " (eigen)"}</span>
            <span class="u-st ${cls}"><span class="u-dot"></span>${o.stoerung ? "Störung" : on ? "ein" : "aus"}</span></div>`;
        })
        .join("");
      return `<div class="u-grp">
        <div class="u-gh" data-info="${haaEsc(g.id)}"><span class="u-gname">${haaEsc(g.name)}</span>${flags}
          <span class="u-gm">${haaEsc(HAA_MODE_TEXT[mode] || mode)}</span></div>
        <div class="u-sub">Zeitplan ${a.zeitplan_soll ? "EIN" : "AUS"} – ${haaEsc(a.zeitplan_grund || "")} · nächster Wechsel ${haaFmtNext(a.naechster_wechsel)}</div>
        ${outs || '<div class="u-sub">keine Steckdose</div>'}</div>`;
    })
    .join("");
  const total = groups.reduce((n, g) => n + (g.a.ausgaenge_details || []).length, 0);
  return `<div class="u-head">${groups.length} Gruppen · ${total} Steckdosen</div>${rows || '<div class="u-sub">Noch keine Gruppe vorhanden.</div>'}`;
};

const HAA_TYPEN = [
  ["schalten", "Schalten", "mdi:power"],
  ["modus", "Modus", "mdi:toggle-switch-variant"],
  ["einstellung", "Einstellung", "mdi:cog-outline"],
  ["fehler", "Fehler", "mdi:alert-circle-outline"],
  ["stopp", "Stopp", "mdi:alert-octagon"],
  ["info", "Info", "mdi:information-outline"],
];
const haaLogStyle = (hoehe) => `
  .l-chips{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}
  .l-chip{font:inherit;font-size:12px;padding:3px 10px;border-radius:999px;cursor:pointer;border:1px solid var(--divider-color);
    background:transparent;color:var(--secondary-text-color)}
  .l-chip.on{background:var(--primary-color);border-color:var(--primary-color);color:var(--text-primary-color,#fff)}
  .l-sep{width:1px;background:var(--divider-color);margin:0 2px}
  .l-list{max-height:${Number(hoehe) || 420}px;overflow:auto}
  .l-day{font-size:11px;font-weight:500;color:var(--secondary-text-color);margin:10px 0 4px;text-transform:uppercase;letter-spacing:.03em}
  .l-e{display:grid;grid-template-columns:20px 64px minmax(0,1fr);gap:6px;align-items:start;font-size:13px;padding:3px 0}
  .l-e ha-icon{--mdc-icon-size:16px;color:var(--secondary-text-color)}
  .l-tm{color:var(--secondary-text-color);font-variant-numeric:tabular-nums}
  .l-tx b{font-weight:500}.l-tx i{color:var(--secondary-text-color);font-style:normal}
  .l-e.fehler ha-icon,.l-e.stopp ha-icon,.l-e.stopp .l-tx{color:var(--error-color,#db4437)}
  .l-foot{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:8px;flex-wrap:wrap;font-size:12px;color:var(--secondary-text-color)}
`;
const haaLogLoad = async (hass, entryId, anzahl) => {
  try {
    return await hass.callWS({ type: `${HAA_DOMAIN}/protokoll`, eintrag_id: entryId || null, anzahl });
  } catch (e) {
    return { fehler: (e && e.message) || String(e) };
  }
};
const haaLogBody = (D, typen, anzahl, extraChips = "") => {
  const chips = `<div class="l-chips">${extraChips}${HAA_TYPEN.map(([k, n]) => `<button class="l-chip ${typen.has(k) ? "on" : ""}" data-typ="${k}">${n}</button>`).join("")}</div>`;
  if (!D) return chips + '<div class="l-foot">Lade …</div>';
  if (D.fehler) return chips + `<div class="l-foot">Fehler: ${haaEsc(D.fehler)}</div>`;
  const icon = Object.fromEntries(HAA_TYPEN.map(([k, , i]) => [k, i]));
  let lastDay = "";
  const list = D.eintraege
    .filter((e) => typen.has(e.typ))
    .map((e) => {
      const d = new Date(e.t);
      const day = d.toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" });
      const sep = day !== lastDay ? `<div class="l-day">${day}</div>` : "";
      lastDay = day;
      return `${sep}<div class="l-e ${e.typ}"><ha-icon icon="${icon[e.typ] || "mdi:circle-small"}"></ha-icon>
        <span class="l-tm">${d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>
        <span class="l-tx"><b>${haaEsc(e.g)}${e.a ? " / " + haaEsc(e.a) : ""}</b> ${haaEsc(e.text)}${e.benutzer ? ` <i>· ${haaEsc(e.benutzer)}</i>` : ""}</span></div>`;
    })
    .join("");
  const more = D.eintraege.length >= anzahl && anzahl < 1000 ? `<button class="l-chip" data-more="1">Ältere laden</button>` : "";
  return `${chips}<div class="l-list">${list || '<div class="l-foot">Keine Einträge.</div>'}</div>
    <div class="l-foot"><span>${D.eintraege.length} von ${D.gesamt} Einträgen (max. 1000 gespeichert)</span>${more}</div>`;
};

class HaaUebersichtCard extends HaaBaseCard {
  _update(force) {
    if (!this._config || !this._hass) return;
    const groups = haaGroups(this._hass);
    const key = groups.map((g) => g.id + JSON.stringify(g.a)).join("|") + haaUebKey(this._hass, groups);
    if (!force && key === this._lastKey) return;
    this._lastKey = key;
    this.shadowRoot.innerHTML = `<ha-card><div class="pad">
      <div class="hdr"><ha-icon icon="mdi:view-list-outline"></ha-icon><span class="ttl">${haaEsc(this._config.title || "Übersicht")}</span></div>
      ${haaUebBody(this._hass, groups)}</div></ha-card><style>${HAA_BASE_STYLE}${HAA_UEB_STYLE}</style>`;
  }
  _click(ev) {
    const el = this._el(ev);
    if (el && el.dataset.info) this._info(el.dataset.info);
  }
  _change() {}
}

class HaaProtokollCard extends HaaBaseCard {
  connectedCallback() {
    this._timer = setInterval(() => this._poll(), 10000);
  }
  disconnectedCallback() {
    clearInterval(this._timer);
  }
  _update(force) {
    if (!this._config || !this._hass) return;
    if (!this._typen) this._typen = new Set(HAA_TYPEN.map((t) => t[0]));
    if (!this._anzahl) this._anzahl = this._config.anzahl || 50;
    const groups = haaGroups(this._hass);
    const sel = this._config.entity ? this._config.entity : this._sel !== undefined ? this._sel : "";
    const key = sel + "|" + groups.map((g) => g.id).join();
    if (!force && key === this._lastKey) return;
    this._lastKey = key;
    this._groups = groups;
    this._selId = sel;
    this._load();
  }
  _entryId() {
    const s = this._selId && this._hass.states[this._selId];
    return s ? s.attributes.eintrag_id : null;
  }
  async _load() {
    const req = (this._req = (this._req || 0) + 1);
    const data = await haaLogLoad(this._hass, this._entryId(), this._anzahl);
    if (req !== this._req) return;
    this._data = data;
    this._render();
  }
  async _poll() {
    if (!this._hass || !this._data || this._data.fehler) return;
    const res = await haaLogLoad(this._hass, this._entryId(), 1);
    if (!res.fehler && res.seq !== this._data.seq) this._load();
  }
  _click(ev) {
    const el = this._el(ev);
    if (!el) return;
    if (el.dataset.typ) {
      const t = el.dataset.typ;
      if (this._typen.has(t)) this._typen.delete(t);
      else this._typen.add(t);
      this._render();
    } else if (el.dataset.more) {
      this._anzahl = Math.min(1000, this._anzahl + 100);
      this._load();
    }
  }
  _change(ev) {
    if (ev.target.dataset.group !== undefined) {
      this._sel = ev.target.value;
      this._update(true);
    }
  }
  _render() {
    const head = `<div class="hdr"><ha-icon icon="mdi:history"></ha-icon><span class="ttl">${haaEsc(this._config.title || "Protokoll")}</span>
      ${this._groupSelect(this._groups || [], this._selId, true)}</div>`;
    const scroll = this.shadowRoot.querySelector(".l-list");
    const top = scroll ? scroll.scrollTop : 0;
    this.shadowRoot.innerHTML = `<ha-card><div class="pad">${head}${haaLogBody(this._data, this._typen, this._anzahl)}</div></ha-card><style>${HAA_BASE_STYLE}${haaLogStyle(this._config.hoehe)}</style>`;
    const ns = this.shadowRoot.querySelector(".l-list");
    if (ns) ns.scrollTop = top;
  }
}

for (const [tag, cls, name, desc] of [
  ["hand-auto-aus-kalender-card", HaaKalenderCard, "Hand Automatik Aus – Kalender", "Monatsansicht einer Gruppe, Tage auslassen."],
  ["hand-auto-aus-uebersicht-card", HaaUebersichtCard, "Hand Automatik Aus – Übersicht", "Alle Gruppen und Steckdosen auf einen Blick."],
  ["hand-auto-aus-protokoll-card", HaaProtokollCard, "Hand Automatik Aus – Protokoll", "Schaltvorgänge, Änderungen und Fehler."],
]) {
  if (!customElements.get(tag)) {
    customElements.define(tag, cls);
    window.customCards = window.customCards || [];
    window.customCards.push({ type: tag, name, description: desc, preview: false });
  }
}
