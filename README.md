# SpamCheck

<p align="center">
  <img src="brand/icon.png" alt="SpamCheck" width="160">
</p>

Integrazione per Home Assistant (installabile da HACS) che riceve dalla centralina Asterisk le chiamate inoltrate, le gestisce con frasi vocali (Piper), ascolto e trascrizione (Whisper), musica e segreteria, e mostra la cronologia delle chiamate in un pannello laterale.

## Installazione da HACS

1. HACS → Integrazioni → menu ⋮ → **Repository personalizzati**
2. URL: `https://github.com/LabirintoDigitale/SpamCheck`, categoria **Integration**
3. Installa **SpamCheck**, riavvia Home Assistant
4. Impostazioni → Dispositivi e servizi → **Aggiungi integrazione** → SpamCheck

## Sviluppo

Ogni push su `main` crea automaticamente una nuova versione (tag `vX.Y.Z` e release GitHub) e aggiorna `manifest.json`.

## Licenza

Distribuito con licenza MIT. Vedi il file [LICENSE](LICENSE).
