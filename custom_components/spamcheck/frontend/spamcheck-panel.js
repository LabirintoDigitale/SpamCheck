// Pannello SpamCheck nella barra laterale di Home Assistant.
// Cronologia per numero, versione dell'integrazione e impostazioni (ingranaggio in alto a destra).
// Nessun build: un custom element semplice. Tutti i testi arrivano dal sensore o dalle
// impostazioni e vengono inseriti con textContent, quindi non vengono mai interpretati come HTML.

const STYLE = `
  :host { display: block; height: 100%; box-sizing: border-box; }
  .page { padding: 16px; color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
  .top { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 8px 0 16px; }
  h1 { font-size: 22px; font-weight: 400; margin: 0; }
  .version { font-size: 13px; color: var(--secondary-text-color); margin-left: 8px; }
  .gear { border: 0; background: none; cursor: pointer; color: var(--primary-text-color); padding: 8px; border-radius: 50%; display: flex; }
  .gear:hover { background: var(--secondary-background-color); }
  .gear.active { color: var(--primary-color); }
  .grid { display: grid; grid-template-columns: minmax(220px, 300px) 1fr; gap: 16px; }
  @media (max-width: 760px) { .grid { grid-template-columns: 1fr; } }
  .card { background: var(--card-background-color, #fff); border-radius: 12px; box-shadow: var(--ha-card-box-shadow, none); overflow: hidden; margin-bottom: 16px; }
  .card h2 { font-size: 16px; font-weight: 500; margin: 0; padding: 14px 16px; border-bottom: 1px solid var(--divider-color); }
  .num { display: flex; justify-content: space-between; align-items: center; width: 100%; padding: 12px 16px; border: 0; background: none; color: inherit; cursor: pointer; text-align: left; border-bottom: 1px solid var(--divider-color); font: inherit; }
  .num:hover { background: var(--secondary-background-color); }
  .num.active { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .num .meta { font-size: 12px; opacity: 0.75; display: block; margin-top: 2px; max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .badge { min-width: 26px; text-align: center; padding: 2px 8px; border-radius: 12px; background: var(--secondary-background-color); font-size: 13px; }
  .num.active .badge { background: rgba(255,255,255,0.25); }
  table { width: 100%; border-collapse: collapse; font-size: 14px; }
  th, td { text-align: left; padding: 10px 16px; border-bottom: 1px solid var(--divider-color); vertical-align: top; }
  th { font-weight: 500; color: var(--secondary-text-color); font-size: 12px; text-transform: uppercase; letter-spacing: .03em; }
  td.when { white-space: nowrap; color: var(--secondary-text-color); width: 1%; }
  .empty { padding: 24px 16px; color: var(--secondary-text-color); }
  .settings { padding: 16px; display: grid; gap: 14px; }
  .settings textarea { width: 100%; box-sizing: border-box; font: inherit; padding: 8px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: inherit; resize: vertical; }
  .settings label > span:first-child { font-weight: 500; }
  .settings label { display: grid; gap: 6px; font-size: 14px; }
  .settings .hint { font-size: 12px; color: var(--secondary-text-color); }
  .settings input[type=range] { width: 100%; }
  .settings select { padding: 8px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: inherit; font: inherit; }
  .actions { display: flex; align-items: center; gap: 12px; }
  .save { padding: 8px 16px; border: 0; border-radius: 8px; background: var(--primary-color); color: var(--text-primary-color, #fff); cursor: pointer; font: inherit; }
  .status { font-size: 13px; color: var(--secondary-text-color); }
  .error { color: var(--error-color, #b00020); }
  [hidden] { display: none !important; }
`;

const AFTER_MUSIC_OPTIONS = [
  ["hangup", "Riaggancia"],
  ["voicemail", "Invia alla segreteria"],
];

// Per ogni numero: quante chiamate erano già state viste (salvate nel browser).
const SEEN_KEY = "spamcheck_visti";

function seenMap() {
  try {
    return JSON.parse(localStorage.getItem(SEEN_KEY) || "{}");
  } catch (err) {
    return {};
  }
}

function markSeen(numero, count) {
  const map = seenMap();
  map[numero] = count;
  try {
    localStorage.setItem(SEEN_KEY, JSON.stringify(map));
  } catch (err) {
    // memoria del browser piena o disabilitata: il badge resta com'è
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

class SpamCheckPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._selected = null;
    this._built = false;
    this._settings = null;
    this._settingsOpen = false;
    this._loading = false;
  }

  set hass(hass) {
    this._hass = hass;
    if (this._mediaPicker) this._mediaPicker.hass = hass;
    if (!this._settings && !this._loading) this._loadSettings();
    if (!this._calls && !this._callsLoading) this._loadCalls();
    this._renderHistory();
  }

  set narrow(value) {
    this._narrow = value;
  }

  connectedCallback() {
    this._build();
    this._renderHistory();
    // le chiamate del centralino si aggiornano ogni minuto
    this._callsTimer = setInterval(() => this._loadCalls(), 60000);
  }

  disconnectedCallback() {
    clearInterval(this._callsTimer);
  }

  async _loadCalls() {
    if (!this._hass || this._callsLoading) return;
    this._callsLoading = true;
    try {
      const res = await this._hass.callWS({ type: "spamcheck/calls/list" });
      this._calls = res.calls || [];
    } catch (err) {
      this._calls = this._calls || [];
    } finally {
      this._callsLoading = false;
      this._renderHistory();
    }
  }

  _appendCalls() {
    const card = el("div", "card");
    card.appendChild(el("h2", null, "Chiamate ricevute sul centralino"));
    const calls = this._calls || [];
    if (!calls.length) {
      card.appendChild(el("div", "meta", "Nessuna chiamata registrata."));
    } else {
      const table = el("table");
      const thead = el("thead");
      const headRow = el("tr");
      for (const label of ["Data", "Ora", "Numero", "Nome", "Destinazione"]) headRow.appendChild(el("th", null, label));
      thead.appendChild(headRow);
      table.appendChild(thead);
      const tbody = el("tbody");
      for (const c of calls) {
        const tr = el("tr");
        tr.appendChild(el("td", "when", c.data || ""));
        tr.appendChild(el("td", "when", c.ora || ""));
        tr.appendChild(el("td", null, c.numero || ""));
        tr.appendChild(el("td", null, c.nome || ""));
        tr.appendChild(el("td", null, c.destinazione || ""));
        tbody.appendChild(tr);
      }
      table.appendChild(tbody);
      card.appendChild(table);
    }
    this._historyBox.appendChild(card);
  }

  _build() {
    if (this._built) return;
    this._built = true;
    const style = document.createElement("style");
    style.textContent = STYLE;
    this.shadowRoot.appendChild(style);

    this._page = el("div", "page");
    this.shadowRoot.appendChild(this._page);

    const top = el("div", "top");
    const title = el("div");
    title.style.display = "flex";
    title.style.alignItems = "baseline";
    title.appendChild(el("h1", null, "SpamCheck: cronologia chiamate"));
    this._version = el("span", "version", "");
    title.appendChild(this._version);
    top.appendChild(title);

    this._gear = el("button", "gear");
    this._gear.title = "Impostazioni";
    this._gear.setAttribute("aria-label", "Impostazioni");
    const icon = document.createElement("ha-icon");
    icon.setAttribute("icon", "mdi:cog");
    this._gear.appendChild(icon);
    this._gear.addEventListener("click", () => {
      this._settingsOpen = !this._settingsOpen;
      this._gear.classList.toggle("active", this._settingsOpen);
      this._settingsCard.hidden = !this._settingsOpen;
    });
    top.appendChild(this._gear);
    this._page.appendChild(top);

    this._settingsCard = this._buildSettingsCard();
    this._settingsCard.hidden = true;
    this._page.appendChild(this._settingsCard);

    this._historyBox = el("div");
    this._page.appendChild(this._historyBox);
  }

  _buildSettingsCard() {
    const card = el("div", "card");
    card.appendChild(el("h2", null, "Impostazioni"));
    const form = el("div", "settings");

    const delayLabel = el("label");
    delayLabel.appendChild(el("span", null, "Secondi di attesa dopo la musica"));
    this._delayValue = el("span", "hint", "");
    delayLabel.appendChild(this._delayValue);
    this._delay = document.createElement("input");
    this._delay.type = "range";
    this._delay.min = "0";
    this._delay.max = "180";
    this._delay.step = "5";
    this._delay.addEventListener("input", () => {
      this._delayValue.textContent = `${this._delay.value} s`;
    });
    delayLabel.appendChild(this._delay);
    form.appendChild(delayLabel);

    const musicLabel = el("label");
    musicLabel.appendChild(el("span", null, "Dopo la musica"));
    this._afterMusic = document.createElement("select");
    for (const [value, text] of AFTER_MUSIC_OPTIONS) {
      const opt = document.createElement("option");
      opt.value = value;
      opt.textContent = text;
      this._afterMusic.appendChild(opt);
    }
    musicLabel.appendChild(this._afterMusic);
    form.appendChild(musicLabel);

    const normalLabel = el("label");
    this._normalToSpam = document.createElement("input");
    this._normalToSpam.type = "checkbox";
    normalLabel.appendChild(this._normalToSpam);
    normalLabel.appendChild(el("span", null, " Manda a SpamCheck anche le chiamate normali che non rispondono"));
    form.appendChild(normalLabel);

    const normalDelayLabel = el("label");
    normalDelayLabel.appendChild(el("span", null, "Secondi di squillo prima di passare a SpamCheck"));
    this._normalDelay = document.createElement("input");
    this._normalDelay.type = "number";
    this._normalDelay.min = "5";
    this._normalDelay.max = "120";
    this._normalDelay.step = "1";
    normalDelayLabel.appendChild(this._normalDelay);
    form.appendChild(normalDelayLabel);

    this._phrase1 = this._textField(form, "Frase 1", "Detta per prima nelle chiamate da SPAM:numero o dirette.");
    this._phraseTransfer = this._textField(form, "Frase 1 per chiamate dal 333", "Vuota = usa la Frase 1.");
    this._phrase2 = this._textField(form, "Frase 2", "Detta dopo l'ascolto del chiamante.");
    this._mp3 = this._textField(form, "File MP3 (percorso)", "Vuoto = usa il file scelto dai Media qui sotto, se presente.", 1);

    // Selettore dei file dei Media di Home Assistant, come prima
    const mediaLabel = el("label");
    mediaLabel.appendChild(el("span", null, "File MP3 dai Media di Home Assistant"));
    this._mediaPicker = document.createElement("ha-selector");
    this._mediaPicker.selector = { media: { accept: ["audio/*"] } };
    this._mediaPicker.label = "File MP3";
    this._mediaPicker.addEventListener("value-changed", (ev) => {
      this._mediaValue = ev.detail.value;
    });
    mediaLabel.appendChild(this._mediaPicker);
    form.appendChild(mediaLabel);

    const actions = el("div", "actions");
    this._save = el("button", "save", "Salva");
    this._save.addEventListener("click", () => this._saveSettings());
    actions.appendChild(this._save);
    this._status = el("span", "status", "");
    actions.appendChild(this._status);
    form.appendChild(actions);

    card.appendChild(form);
    return card;
  }

  _textField(form, labelText, hint = "", rows = 2) {
    const label = el("label");
    label.appendChild(el("span", null, labelText));
    if (hint) label.appendChild(el("span", "hint", hint));
    const area = document.createElement("textarea");
    area.rows = rows;
    area.style.font = "inherit";
    area.style.padding = "8px";
    area.style.borderRadius = "8px";
    area.style.border = "1px solid var(--divider-color)";
    area.style.background = "var(--card-background-color)";
    area.style.color = "inherit";
    label.appendChild(area);
    form.appendChild(label);
    return area;
  }

  _fillSettings() {
    if (!this._settings) return;
    this._version.textContent = `v${this._settings.version || ""}`;
    this._delay.value = String(this._settings.hangup_delay);
    this._delayValue.textContent = `${this._settings.hangup_delay} s`;
    this._afterMusic.value = this._settings.after_music;
    this._normalToSpam.checked = !!this._settings.normal_to_spam;
    this._normalDelay.value = String(this._settings.normal_delay ?? 25);
    this._phrase1.value = this._settings.phrase_1 || "";
    this._phraseTransfer.value = this._settings.phrase_transfer || "";
    this._phrase2.value = this._settings.phrase_2 || "";
    this._mp3.value = this._settings.mp3_path || "";
    this._mediaValue = this._settings.mp3_media || {};
    if (this._mediaPicker) {
      this._mediaPicker.value = this._mediaValue;
    }
  }

  async _loadSettings() {
    if (!this._hass) return;
    this._loading = true;
    try {
      this._settings = await this._hass.callWS({ type: "spamcheck/settings/get" });
      this._fillSettings();
    } catch (err) {
      this._status.textContent = "Impostazioni non disponibili";
      this._status.classList.add("error");
    } finally {
      this._loading = false;
    }
  }

  async _saveSettings() {
    this._status.classList.remove("error");
    this._status.textContent = "Salvataggio…";
    try {
      const values = {
        hangup_delay: Number(this._delay.value),
        after_music: this._afterMusic.value,
        normal_to_spam: this._normalToSpam.checked,
        normal_delay: Number(this._normalDelay.value),
        phrase_1: this._phrase1.value.trim(),
        phrase_transfer: this._phraseTransfer.value.trim(),
        phrase_2: this._phrase2.value.trim(),
        mp3_path: this._mp3.value.trim(),
        mp3_media: this._mediaValue || {},
      };
      await this._hass.callWS({ type: "spamcheck/settings/set", ...values });
      this._settings = { ...this._settings, ...values };
      this._status.textContent = "Salvato";
    } catch (err) {
      this._status.textContent = `Errore: ${err && err.message ? err.message : err}`;
      this._status.classList.add("error");
    }
  }

  _numbers() {
    const states = this._hass ? this._hass.states : {};
    const seen = seenMap();
    return Object.values(states)
      .filter((s) => s.attributes && typeof s.attributes.numero === "string" && Array.isArray(s.attributes.chiamate))
      .map((s) => ({
        numero: s.attributes.numero,
        nome: s.attributes.nome || "",
        count: Number(s.state) || 0,
        // messaggi arrivati dopo l'ultima volta che hai aperto questo numero
        nuovi: Math.max(0, (Number(s.state) || 0) - (seen[s.attributes.numero] || 0)),
        ultimo: s.attributes.ultimo_messaggio || "",
        chiamate: s.attributes.chiamate,
      }))
      .sort((a, b) => b.count - a.count || a.numero.localeCompare(b.numero));
  }

  _renderHistory() {
    if (!this._historyBox || !this._hass) return;
    const numbers = this._numbers();
    if (!numbers.some((n) => n.numero === this._selected)) {
      this._selected = numbers.length ? numbers[0].numero : null;
    }
    const selected = numbers.find((n) => n.numero === this._selected) || null;
    // Il numero aperto è visto: i suoi messaggi non risultano più nuovi
    if (selected) markSeen(selected.numero, selected.count);

    this._historyBox.textContent = "";
    if (!numbers.length) {
      this._historyBox.appendChild(el("div", "card empty", "Nessuna chiamata ancora registrata."));
      this._appendCalls();
      return;
    }

    const grid = el("div", "grid");

    const listCard = el("div", "card");
    listCard.appendChild(el("h2", null, "Numeri"));
    for (const n of numbers) {
      const btn = el("button", "num" + (n.numero === this._selected ? " active" : ""));
      const left = el("span");
      left.appendChild(document.createTextNode(n.nome || n.numero));
      left.appendChild(el("span", "meta", n.nome ? `${n.numero} · ${n.ultimo || "(nessun testo riconosciuto)"}` : (n.ultimo || "(nessun testo riconosciuto)")));
      btn.appendChild(left);
      if (n.nuovi > 0) btn.appendChild(el("span", "badge", n.nuovi));
      btn.addEventListener("click", () => {
        this._selected = n.numero;
        this._renderHistory();
      });
      listCard.appendChild(btn);
    }
    grid.appendChild(listCard);

    const detailCard = el("div", "card");
    const selectedLabel = selected ? (selected.nome ? `${selected.nome} (${selected.numero})` : selected.numero) : "";
    detailCard.appendChild(el("h2", null, selected ? `Chiamate da ${selectedLabel}` : "Dettagli"));
    if (selected) {
      const table = el("table");
      const thead = el("thead");
      const headRow = el("tr");
      for (const label of ["Data", "Ora", "Messaggio"]) headRow.appendChild(el("th", null, label));
      thead.appendChild(headRow);
      table.appendChild(thead);
      const tbody = el("tbody");
      for (const c of selected.chiamate) {
        const tr = el("tr");
        tr.appendChild(el("td", "when", c.data || ""));
        tr.appendChild(el("td", "when", c.ora || ""));
        tr.appendChild(el("td", null, c.messaggio || ""));
        tbody.appendChild(tr);
      }
      table.appendChild(tbody);
      detailCard.appendChild(table);
    }
    grid.appendChild(detailCard);

    this._historyBox.appendChild(grid);
    this._appendCalls();
  }
}

if (!customElements.get("spamcheck-panel")) {
  customElements.define("spamcheck-panel", SpamCheckPanel);
}
