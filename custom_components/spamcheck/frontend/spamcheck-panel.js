// Pannello SpamCheck nella barra laterale di Home Assistant.
// Cronologia per numero, versione dell'integrazione e impostazioni (ingranaggio in alto a destra).
// Nessun build: un custom element semplice. Tutti i testi arrivano dal sensore o dalle
// impostazioni e vengono inseriti con textContent, quindi non vengono mai interpretati come HTML.

const STYLE = `
  :host { display: block; height: 100%; box-sizing: border-box; }
  .page {
    min-height: 100%; box-sizing: border-box; padding: 16px; color: #d6faff;
    font-family: var(--paper-font-body1_-_font-family, sans-serif);
    background: radial-gradient(ellipse at top, #0b2538 0%, #05080d 70%);
  }
  .top { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 8px 0 16px; }
  h1 { font-size: 22px; font-weight: 300; letter-spacing: .06em; text-transform: uppercase; margin: 0; color: #7ff6ff; text-shadow: 0 0 8px rgba(0,229,255,.6); }
  .version { font-family: ui-monospace, monospace; font-size: 12px; color: #5fdcff; margin-left: 8px; opacity: .8; }
  .gear { border: 1px solid rgba(0,229,255,.4); background: rgba(0,229,255,.08); cursor: pointer; color: #5fdcff; padding: 8px; border-radius: 50%; display: flex; box-shadow: 0 0 10px rgba(0,229,255,.25); }
  .gear:hover { background: rgba(0,229,255,.2); }
  .gear.active { color: #001018; background: #00e5ff; }
  .grid { display: grid; grid-template-columns: minmax(220px, 300px) 1fr; gap: 16px; }
  @media (max-width: 760px) { .grid { grid-template-columns: 1fr; } }
  .card {
    background: rgba(6,16,26,.85); border: 1px solid rgba(0,229,255,.35); border-radius: 12px;
    box-shadow: 0 0 18px rgba(0,229,255,.15), inset 0 0 24px rgba(0,229,255,.04); overflow: hidden; margin-bottom: 16px;
  }
  .card h2 {
    font-size: 13px; font-weight: 500; letter-spacing: .12em; text-transform: uppercase; margin: 0;
    padding: 14px 16px; border-bottom: 1px solid rgba(0,229,255,.25); color: #7ff6ff;
  }
  .num {
    display: flex; justify-content: space-between; align-items: center; width: 100%; padding: 12px 16px;
    border: 0; border-bottom: 1px solid rgba(0,229,255,.15); background: none; color: #d6faff; cursor: pointer;
    text-align: left; font: inherit; border-left: 3px solid transparent;
  }
  .num:hover { background: rgba(0,229,255,.06); }
  .num.active { background: rgba(0,229,255,.14); border-left-color: #00e5ff; box-shadow: inset 0 0 14px rgba(0,229,255,.12); }
  .num .meta { font-size: 12px; opacity: .65; display: block; margin-top: 2px; max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .badge { min-width: 26px; text-align: center; padding: 2px 8px; border-radius: 12px; background: #00e5ff; color: #001018; font-family: ui-monospace, monospace; font-size: 12px; font-weight: 600; box-shadow: 0 0 8px rgba(0,229,255,.6); }
  table { width: 100%; border-collapse: collapse; font-size: 14px; }
  th, td { text-align: left; padding: 10px 16px; border-bottom: 1px solid rgba(0,229,255,.12); vertical-align: top; }
  th { font-weight: 500; color: #5fdcff; font-size: 11px; text-transform: uppercase; letter-spacing: .12em; }
  td.when { white-space: nowrap; color: #8fe9f7; width: 1%; font-family: ui-monospace, monospace; font-size: 13px; }
  .empty { padding: 24px 16px; color: #5fdcff; opacity: .8; }
  .settings { padding: 16px; display: grid; gap: 14px; }
  .settings textarea, .settings input[type=number], .settings select {
    box-sizing: border-box; font: inherit; padding: 8px 10px; border-radius: 8px;
    border: 1px solid #2de0a5; background: #2b3038; color: #e8fff8; outline: none;
  }
  .settings textarea { width: 50%; min-width: 260px; resize: vertical; }
  .settings select { width: 100%; }
  .settings input[type=number] { width: 96px; }
  .settings input:focus, .settings textarea:focus, .settings select:focus {
    border-color: #00e5ff; box-shadow: 0 0 10px rgba(0,229,255,.35);
  }
  .settings label > span:first-child { font-weight: 500; color: #7ff6ff; font-size: 13px; letter-spacing: .04em; }
  .settings label { display: grid; gap: 6px; font-size: 14px; }
  .settings label.toggle-row {
    display: flex; flex-direction: row; align-items: center; justify-content: space-between; gap: 16px;
    padding: 10px 12px; border: 1px solid rgba(0,229,255,.25); border-radius: 10px; background: rgba(0,229,255,.04);
  }
  .settings label.toggle-row > span { font-weight: 500; color: #d6faff; font-size: 14px; letter-spacing: normal; }
  .settings input[type=checkbox] { width: 20px; height: 20px; margin: 0; accent-color: #00e5ff; cursor: pointer; flex: none; }
  .settings h3 {
    margin: 10px 0 0; padding-top: 14px; border-top: 1px solid rgba(0,229,255,.25);
    font-size: 13px; font-weight: 500; letter-spacing: .12em; text-transform: uppercase; color: #7ff6ff;
  }
  .settings .hint { font-size: 12px; color: #5fdcff; opacity: .7; }
  .settings input[type=text], .settings input[type=password] {
    width: 50%; min-width: 260px; box-sizing: border-box; padding: 8px 10px; font: inherit;
    background: rgba(0,20,32,.8); color: #d6faff; border: 1px solid rgba(0,229,255,.35); border-radius: 8px;
  }
  .rep-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .rep-out { font-size: 13px; }
  .spam2 { color: #ff6b6b; font-weight: 600; }
  .spam1 { color: #ffb347; }
  .spam0 { color: #5fdcff; opacity: .75; }
  .settings input[type=range] { width: 100%; accent-color: #00e5ff; }
  .actions { display: flex; align-items: center; gap: 12px; }
  .save {
    padding: 8px 18px; border-radius: 8px; border: 1px solid #00e5ff; background: rgba(0,229,255,.12);
    color: #7ff6ff; cursor: pointer; font: inherit; letter-spacing: .08em; text-transform: uppercase;
    box-shadow: 0 0 12px rgba(0,229,255,.3);
  }
  .ext-list { display: grid; gap: 14px; }
  .ext-list:empty { display: none; }
  .ext-row { display: grid; gap: 10px; padding: 12px; border: 1px solid rgba(0,229,255,.25); border-radius: 8px; }
  .ext-row .save, .ext-add { justify-self: start; }
  .save:hover { background: #00e5ff; color: #001018; }
  .status { font-size: 13px; color: #5fdcff; opacity: .8; }
  .error { color: #ff5d7a; }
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
    this._extRows = [];
  }

  set hass(hass) {
    this._hass = hass;
    if (this._mediaPicker) this._mediaPicker.hass = hass;
    if (this._todoPicker) this._todoPicker.hass = hass;
    if (!this._settings && !this._loading) this._loadSettings();
    if (!this._calls && !this._callsLoading) this._loadCalls();
    if (!this._notes && !this._notesLoading) this._loadNotes();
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
    this._notesTimer = setInterval(() => this._loadNotes(), 30000);
  }

  disconnectedCallback() {
    clearInterval(this._callsTimer);
    clearInterval(this._notesTimer);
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

  async _loadNotes() {
    if (!this._hass || this._notesLoading) return;
    this._notesLoading = true;
    try {
      const res = await this._hass.callWS({ type: "spamcheck/notes/list" });
      this._notes = res.numeri || [];
    } catch (err) {
      this._notes = this._notes || [];
    } finally {
      this._notesLoading = false;
      this._renderHistory();
    }
  }

  // Notes: numeri a sinistra, tutte le frasi trascritte del numero scelto a destra
  _appendNotes() {
    const numbers = this._notes || [];
    if (!numbers.length) return;
    if (!numbers.some((n) => n.numero === this._notesSelected)) {
      this._notesSelected = numbers[0].numero;
    }
    const seen = seenMap();
    const selected = numbers.find((n) => n.numero === this._notesSelected);
    markSeen("nota:" + selected.numero, selected.note.length);

    const grid = el("div", "grid");
    const listCard = el("div", "card");
    listCard.appendChild(el("h2", null, "Notes"));
    for (const n of numbers) {
      const btn = el("button", "num" + (n.numero === this._notesSelected ? " active" : ""));
      const left = el("span");
      left.appendChild(document.createTextNode(n.rubrica || n.numero));
      const last = n.note.length ? n.note[0].testo : "";
      left.appendChild(el("span", "meta", n.rubrica ? `${n.numero} · ${last}` : last));
      btn.appendChild(left);
      const nuove = n === selected ? 0 : Math.max(0, n.note.length - (seen["nota:" + n.numero] || 0));
      if (nuove > 0) btn.appendChild(el("span", "badge", nuove));
      btn.addEventListener("click", () => {
        this._notesSelected = n.numero;
        this._renderHistory();
      });
      listCard.appendChild(btn);
    }
    grid.appendChild(listCard);

    const detailCard = el("div", "card");
    const label = selected.rubrica ? `${selected.rubrica} (${selected.numero})` : selected.numero;
    detailCard.appendChild(el("h2", null, `Note da ${label} · ${selected.note.length}`));
    const table = el("table");
    const thead = el("thead");
    const headRow = el("tr");
    for (const h of ["Data", "Ora", "Testo"]) headRow.appendChild(el("th", null, h));
    thead.appendChild(headRow);
    table.appendChild(thead);
    const tbody = el("tbody");
    for (const note of selected.note) {
      const tr = el("tr");
      tr.appendChild(el("td", "when", note.data || ""));
      tr.appendChild(el("td", "when", note.ora || ""));
      tr.appendChild(el("td", null, note.testo || ""));
      tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    detailCard.appendChild(table);
    grid.appendChild(detailCard);
    this._historyBox.appendChild(grid);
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
      for (const label of ["Data", "Ora", "Numero", "Nome", "Destinazione", "Controllo spam"]) headRow.appendChild(el("th", null, label));
      thead.appendChild(headRow);
      table.appendChild(thead);
      const tbody = el("tbody");
      for (const c of calls) {
        const tr = el("tr");
        tr.appendChild(el("td", "when", c.data || ""));
        tr.appendChild(el("td", "when", c.ora || ""));
        tr.appendChild(el("td", null, c.numero || ""));
        tr.appendChild(el("td", null, c.rubrica || c.nome || ""));
        tr.appendChild(el("td", null, c.destinazione || ""));
        // solo per i numeri senza nome: tellows o IPQualityScore (rosso pericoloso, arancione sospetto)
        const sp = c.spam;
        tr.appendChild(el("td", sp ? `spam${Math.max(0, Math.min(2, Number(sp.livello) || 0))}` : null, sp ? sp.testo || "" : ""));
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
    title.style.alignItems = "center";
    const logo = document.createElement("img");
    logo.src = "/spamcheck_panel/spamcheck-icon.png";
    logo.alt = "";
    logo.style.cssText = "width:40px;height:40px;margin-right:12px;";
    title.appendChild(logo);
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

    const normalLabel = el("label", "toggle-row");
    normalLabel.appendChild(el("span", null, "Manda a SpamCheck anche le chiamate normali che non rispondono"));
    this._normalToSpam = document.createElement("input");
    this._normalToSpam.type = "checkbox";
    normalLabel.appendChild(this._normalToSpam);
    form.appendChild(normalLabel);

    const normalDelayLabel = el("label");
    normalDelayLabel.appendChild(el("span", null, "Secondi di squillo prima di passare a SpamCheck"));
    normalDelayLabel.appendChild(el("span", "hint", "Poi usa la Frase 1 per chiamate dal 333."));
    this._normalDelay = document.createElement("input");
    this._normalDelay.type = "number";
    this._normalDelay.min = "5";
    this._normalDelay.max = "120";
    this._normalDelay.maxLength = 3;
    this._normalDelay.step = "1";
    normalDelayLabel.appendChild(this._normalDelay);
    form.appendChild(normalDelayLabel);

    this._phrase1 = this._textField(form, "Frase 1", "Detta per prima nelle chiamate da SPAM:numero o dirette.");
    this._phraseTransfer = this._textField(form, "Frase 1 per chiamate dal 333", "Vuota = usa la Frase 1.");
    this._phrase2 = this._textField(form, "Frase 2", "Detta dopo l'ascolto del chiamante.");

    // Frasi proprie dell'interno che ha mandato SPAM:numero
    form.appendChild(el("h3", null, "Frasi per interno"));
    form.appendChild(el("span", "hint",
      "Le chiamate girate con SPAM:numero da uno di questi interni usano le sue frasi. Una frase vuota, o un " +
      "interno non in elenco, usa la Frase 1 e la Frase 2 qui sopra."));
    this._extList = el("div", "ext-list");
    form.appendChild(this._extList);
    const extAdd = el("button", "save ext-add", "Aggiungi interno");
    extAdd.addEventListener("click", () => this._addExtRow({}).ext.focus());
    form.appendChild(extAdd);
    form.appendChild(el("h3", null, "Musica"));

    const volumeLabel = el("label");
    volumeLabel.appendChild(el("span", null, "Volume della musica al telefono (0-100)"));
    volumeLabel.appendChild(el("span", "hint", "100 = volume originale del file. 0 = silenzio."));
    this._musicVolume = document.createElement("input");
    this._musicVolume.type = "number";
    this._musicVolume.min = "0";
    this._musicVolume.max = "100";
    this._musicVolume.maxLength = 3;
    this._musicVolume.step = "1";
    volumeLabel.appendChild(this._musicVolume);
    form.appendChild(volumeLabel);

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

    // Notes: numeri in lista con frasi e silenzio propri, poi riaggancio
    form.appendChild(el("h3", null, "Notes"));
    form.appendChild(el("span", "hint",
      "Per i numeri in lista (anche interni): Frase 1 Notes, ascolto, Frase 2 Notes e riaggancio. Niente musica."));
    this._notesNumbers = this._textField(form, "Numeri Notes",
      "Separati da virgola o a capo. Esempio: 411, 32929, +39 333 1234567.", 3);
    this._notesPhrase1 = this._textField(form, "Frase 1 Notes", "Vuota = usa la Frase 1.");
    const notesSilenceLabel = el("label");
    notesSilenceLabel.appendChild(el("span", null, "Secondi di silenzio Notes"));
    notesSilenceLabel.appendChild(el("span", "hint", "Dopo quanti secondi di silenzio la nota è finita (1-30)."));
    this._notesSilence = document.createElement("input");
    this._notesSilence.type = "number";
    this._notesSilence.min = "1";
    this._notesSilence.max = "30";
    this._notesSilence.step = "1";
    notesSilenceLabel.appendChild(this._notesSilence);
    form.appendChild(notesSilenceLabel);
    this._notesPhrase2 = this._textField(form, "Frase 2 Notes", "Detta prima di riagganciare. Vuota = usa la Frase 2.");

    // Lista di attività di Home Assistant in cui inserire ogni nota trascritta
    const todoLabel = el("label");
    todoLabel.appendChild(el("span", null, "Lista di attività per le note"));
    todoLabel.appendChild(el("span", "hint", "Ogni nota diventa un'attività in questa lista. Vuota = nessuna lista."));
    this._todoPicker = document.createElement("ha-selector");
    this._todoPicker.selector = { entity: { filter: { domain: "todo" } } };
    this._todoPicker.label = "Lista di attività";
    if (this._hass) this._todoPicker.hass = this._hass;
    this._todoPicker.addEventListener("value-changed", (ev) => {
      this._todoValue = ev.detail.value || "";
    });
    todoLabel.appendChild(this._todoPicker);
    form.appendChild(todoLabel);

    // JAIL: numeri bloccati, aggiunti da qui o con il messaggio JAIL:numero
    form.appendChild(el("h3", null, "JAIL"));
    form.appendChild(el("span", "hint",
      "Numeri bloccati. Si aggiungono anche con il messaggio JAIL:numero e si tolgono con UNJAIL:numero."));
    const jailActionLabel = el("label");
    jailActionLabel.appendChild(el("span", null, "Quando chiama un numero bloccato"));
    this._jailAction = document.createElement("select");
    for (const [value, text] of [["reject", "Rifiuta subito la chiamata"], ["spam", "Passala a SpamCheck come SPAM"]]) {
      const opt = document.createElement("option");
      opt.value = value;
      opt.textContent = text;
      this._jailAction.appendChild(opt);
    }
    jailActionLabel.appendChild(this._jailAction);
    form.appendChild(jailActionLabel);
    this._jailNumbers = this._textField(form, "Numeri bloccati (JAIL)",
      "Separati da virgola o a capo. Esempio: 3331234567, +39 02 1234567.", 3);

    // Controllo spam dei numeri che chiamano il centralino (solo quelli senza nome)
    form.appendChild(el("h3", null, "Controllo spam"));
    form.appendChild(el("span", "hint",
      "Per ogni chiamata da un numero senza nome (non in rubrica) chiede a tellows o IPQualityScore se è spam o truffa " +
      "e lo scrive nella lista delle chiamate ricevute. Ogni numero si controlla una volta ogni 30 giorni."));
    const repLabel = el("label");
    repLabel.appendChild(el("span", null, "Servizio"));
    this._repProvider = document.createElement("select");
    for (const [value, text] of [["off", "Spento"], ["tellows", "tellows"], ["ipqs", "IPQualityScore"]]) {
      const opt = document.createElement("option");
      opt.value = value;
      opt.textContent = text;
      this._repProvider.appendChild(opt);
    }
    repLabel.appendChild(this._repProvider);
    form.appendChild(repLabel);
    this._tellowsPartner = this._inputField(form, "tellows: partner", "Il nome partner dato da tellows.", "text");
    this._tellowsKey = this._inputField(form, "tellows: chiave API", "", "password");
    this._ipqsKey = this._inputField(form, "IPQualityScore: chiave API", "", "password");
    this._repUsed = el("span", "hint", "");
    form.appendChild(this._repUsed);
    const testLabel = el("label");
    testLabel.appendChild(el("span", null, "Prova un numero"));
    testLabel.appendChild(el("span", "hint", "Salva prima. Usa un controllo del mese, se il numero non è già in memoria."));
    const testRow = el("div", "rep-row");
    this._repTestNumber = document.createElement("input");
    this._repTestNumber.type = "text";
    this._repTestNumber.placeholder = "Es. 0212345678";
    testRow.appendChild(this._repTestNumber);
    const testBtn = el("button", "save", "Prova");
    testBtn.addEventListener("click", () => this._testReputation());
    testRow.appendChild(testBtn);
    testLabel.appendChild(testRow);
    this._repOut = el("span", "rep-out", "");
    testLabel.appendChild(this._repOut);
    form.appendChild(testLabel);

    // Display e suoneria dei telefoni mentre squillano
    form.appendChild(el("h3", null, "Display dei telefoni"));
    form.appendChild(el("span", "hint",
      "Mentre squilla, il telefono mostra il nome della rubrica oppure l'esito del controllo spam " +
      "(es. \"SPAM 9/9 Telemarketing\", \"Sospetto 7/9\", \"OK 3/9\"). Il controllo spam aspetta al massimo 2,5 secondi."));
    const displayLabel = el("label", "toggle-row");
    displayLabel.appendChild(el("span", null, "Mostra nome o esito spam sul display"));
    this._displayName = document.createElement("input");
    this._displayName.type = "checkbox";
    displayLabel.appendChild(this._displayName);
    form.appendChild(displayLabel);
    this._alertSpam = this._inputField(form, "Suoneria per i numeri SPAM (Alert-Info)",
      "Valore dell'header Alert-Info, dipende dal telefono. Es. Yealink: <http://127.0.0.1>;info=Bellcore-dr4. Vuoto = suoneria normale.", "text");
    this._alertSuspect = this._inputField(form, "Suoneria per i numeri sospetti (Alert-Info)",
      "Es. <http://127.0.0.1>;info=Bellcore-dr2. Vuoto = suoneria normale.", "text");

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

  _inputField(form, labelText, hint, type) {
    const label = el("label");
    label.appendChild(el("span", null, labelText));
    if (hint) label.appendChild(el("span", "hint", hint));
    const input = document.createElement("input");
    input.type = type;
    input.autocomplete = "off";
    input.spellcheck = false;
    label.appendChild(input);
    form.appendChild(label);
    return input;
  }

  async _testReputation() {
    const number = this._repTestNumber.value.trim();
    if (!number) return;
    this._repOut.className = "rep-out";
    this._repOut.textContent = "Controllo…";
    try {
      const res = await this._hass.callWS({ type: "spamcheck/reputation/test", number });
      this._repOut.textContent = res.testo || "";
      if (res.ok) this._repOut.classList.add(`spam${Math.max(0, Math.min(2, Number(res.livello) || 0))}`);
      if (typeof res.usati === "number") this._repUsed.textContent = `Controlli fatti questo mese: ${res.usati}`;
    } catch (err) {
      this._repOut.textContent = `Errore: ${err && err.message ? err.message : err}`;
    }
  }

  _addExtRow(item) {
    const box = el("div", "ext-row");
    const row = {
      ext: this._inputField(box, "Interno", "Quello dell'account SIP di NaviSIP, per esempio 411.", "text"),
      phrase1: this._textField(box, "Frase 1", "Vuota = usa la Frase 1 generale."),
      phrase2: this._textField(box, "Frase 2", "Vuota = usa la Frase 2 generale."),
    };
    row.ext.value = item.ext || "";
    row.phrase1.value = item.phrase_1 || "";
    row.phrase2.value = item.phrase_2 || "";
    const remove = el("button", "save", "Togli");
    remove.addEventListener("click", () => {
      this._extRows = this._extRows.filter((r) => r !== row);
      box.remove();
    });
    box.appendChild(remove);
    this._extRows.push(row);
    this._extList.appendChild(box);
    return row;
  }

  _extValues() {
    const list = this._extRows.map((r) => ({
      ext: r.ext.value.trim(),
      phrase_1: r.phrase1.value.trim(),
      phrase_2: r.phrase2.value.trim(),
    })).filter((v) => v.ext || v.phrase_1 || v.phrase_2);
    const seen = new Set();
    for (const v of list) {
      if (!v.ext) throw new Error("in una delle frasi per interno manca l'interno");
      if (!v.phrase_1 && !v.phrase_2) throw new Error(`l'interno ${v.ext} non ha nessuna frase`);
      const key = v.ext.toLowerCase();
      if (seen.has(key)) throw new Error(`l'interno ${v.ext} è in elenco due volte`);
      seen.add(key);
    }
    return list;
  }

  _textField(form, labelText, hint = "", rows = 2) {
    const label = el("label");
    label.appendChild(el("span", null, labelText));
    if (hint) label.appendChild(el("span", "hint", hint));
    const area = document.createElement("textarea");
    area.rows = rows;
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
    this._extRows = [];
    this._extList.replaceChildren();
    for (const item of this._settings.phrases_ext || []) this._addExtRow(item);
    this._musicVolume.value = String(this._settings.music_volume ?? 100);
    this._notesNumbers.value = this._settings.notes_numbers || "";
    this._notesPhrase1.value = this._settings.notes_phrase_1 || "";
    this._notesPhrase2.value = this._settings.notes_phrase_2 || "";
    this._notesSilence.value = String(this._settings.notes_silence ?? 3);
    this._todoValue = this._settings.notes_todo || "";
    if (this._todoPicker) this._todoPicker.value = this._todoValue;
    this._jailAction.value = this._settings.jail_action || "reject";
    this._jailNumbers.value = this._settings.jail_numbers || "";
    this._repProvider.value = this._settings.rep_provider || "off";
    this._tellowsPartner.value = this._settings.tellows_partner || "";
    this._tellowsKey.value = this._settings.tellows_key || "";
    this._displayName.checked = this._settings.display_name !== false;
    this._alertSpam.value = this._settings.alert_spam || "";
    this._alertSuspect.value = this._settings.alert_suspect || "";
    this._ipqsKey.value = this._settings.ipqs_key || "";
    this._repUsed.textContent = `Controlli fatti questo mese: ${this._settings.rep_used || 0}` +
      (this._settings.rep_error ? ` · ultimo errore: ${this._settings.rep_error}` : "");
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
        phrases_ext: this._extValues(),
        mp3_media: this._mediaValue || {},
        music_volume: Math.min(100, Math.max(0, Math.round(Number(this._musicVolume.value)))),
        notes_numbers: this._notesNumbers.value.trim(),
        notes_phrase_1: this._notesPhrase1.value.trim(),
        notes_phrase_2: this._notesPhrase2.value.trim(),
        notes_silence: Math.min(30, Math.max(1, Math.round(Number(this._notesSilence.value) || 3))),
        notes_todo: this._todoValue || "",
        jail_action: this._jailAction.value,
        jail_numbers: this._jailNumbers.value.trim(),
        rep_provider: this._repProvider.value,
        tellows_partner: this._tellowsPartner.value.trim(),
        tellows_key: this._tellowsKey.value.trim(),
        display_name: this._displayName.checked,
        alert_spam: this._alertSpam.value.trim(),
        alert_suspect: this._alertSuspect.value.trim(),
        ipqs_key: this._ipqsKey.value.trim(),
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
      this._appendNotes();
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
    this._appendNotes();
    this._appendCalls();
  }
}

if (!customElements.get("spamcheck-panel")) {
  customElements.define("spamcheck-panel", SpamCheckPanel);
}
