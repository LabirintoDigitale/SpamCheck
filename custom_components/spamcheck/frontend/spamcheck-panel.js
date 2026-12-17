// Pannello SpamCheck nella barra laterale di Home Assistant.
// Mostra i numeri che hanno chiamato e la cronologia con data, ora e messaggio tradotto.
// Nessun build: un custom element semplice. Tutti i testi arrivano dal sensore e vengono
// inseriti con textContent, quindi il contenuto della trascrizione non viene mai interpretato come HTML.

const STYLE = `
  :host { display: block; height: 100%; box-sizing: border-box; }
  .page { padding: 16px; color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
  h1 { font-size: 22px; font-weight: 400; margin: 8px 0 16px; }
  .grid { display: grid; grid-template-columns: minmax(220px, 300px) 1fr; gap: 16px; }
  @media (max-width: 760px) { .grid { grid-template-columns: 1fr; } }
  .card { background: var(--card-background-color, #fff); border-radius: 12px; box-shadow: var(--ha-card-box-shadow, none); overflow: hidden; }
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
`;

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
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  set narrow(value) {
    this._narrow = value;
  }

  connectedCallback() {
    this._build();
    this._render();
  }

  _build() {
    if (this._built) return;
    this._built = true;
    const style = document.createElement("style");
    style.textContent = STYLE;
    this.shadowRoot.appendChild(style);
    this._page = el("div", "page");
    this.shadowRoot.appendChild(this._page);
  }

  _numbers() {
    const states = this._hass ? this._hass.states : {};
    return Object.values(states)
      .filter((s) => s.attributes && typeof s.attributes.numero === "string" && Array.isArray(s.attributes.chiamate))
      .map((s) => ({
        numero: s.attributes.numero,
        count: Number(s.state) || 0,
        ultimo: s.attributes.ultimo_messaggio || "",
        chiamate: s.attributes.chiamate,
      }))
      .sort((a, b) => b.count - a.count || a.numero.localeCompare(b.numero));
  }

  _render() {
    if (!this._page || !this._hass) return;
    const numbers = this._numbers();
    if (!numbers.some((n) => n.numero === this._selected)) {
      this._selected = numbers.length ? numbers[0].numero : null;
    }
    const selected = numbers.find((n) => n.numero === this._selected) || null;

    this._page.textContent = "";
    this._page.appendChild(el("h1", null, "SpamCheck: cronologia chiamate"));

    if (!numbers.length) {
      this._page.appendChild(el("div", "card empty", "Nessuna chiamata ancora registrata."));
      return;
    }

    const grid = el("div", "grid");

    const listCard = el("div", "card");
    listCard.appendChild(el("h2", null, "Numeri"));
    for (const n of numbers) {
      const btn = el("button", "num" + (n.numero === this._selected ? " active" : ""));
      const left = el("span");
      left.appendChild(document.createTextNode(n.numero));
      left.appendChild(el("span", "meta", n.ultimo || "(nessun testo riconosciuto)"));
      btn.appendChild(left);
      btn.appendChild(el("span", "badge", n.count));
      btn.addEventListener("click", () => {
        this._selected = n.numero;
        this._render();
      });
      listCard.appendChild(btn);
    }
    grid.appendChild(listCard);

    const detailCard = el("div", "card");
    detailCard.appendChild(el("h2", null, selected ? `Chiamate da ${selected.numero}` : "Dettagli"));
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

    this._page.appendChild(grid);
  }
}

if (!customElements.get("spamcheck-panel")) {
  customElements.define("spamcheck-panel", SpamCheckPanel);
}
