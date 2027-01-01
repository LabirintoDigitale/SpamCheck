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

## Controllo spam delle chiamate ricevute

Nell'ingranaggio del pannello, sezione **Controllo spam**: scegli **tellows** (partner e chiave API) o
**IPQualityScore** (chiave API). Per ogni chiamata che arriva sul centralino da un numero senza nome (non nella
rubrica LD Contacts e senza nome dal centralino) SpamCheck chiede al servizio se è spam o truffa e lo scrive nella
colonna **Controllo spam** della lista *Chiamate ricevute sul centralino*: rosso pericoloso, arancione sospetto.
Il controllo gira in sottofondo (il dialplan non aspetta), ogni numero si controlla una volta ogni 30 giorni e il
pannello mostra quanti controlli sono stati fatti nel mese.

## Sviluppo

Ogni push su `main` crea automaticamente una nuova versione (tag `vX.Y.Z` e release GitHub) e aggiorna `manifest.json`.

## Licenza

Distribuito con licenza MIT. Vedi il file [LICENSE](LICENSE).

## Frasi per interno

Nel pannello SpamCheck → impostazioni → **Frasi per interno** si può dare a ogni interno la sua Frase 1 e la sua Frase 2.
Valgono per le chiamate girate con `SPAM:numero` da quell'interno; una frase vuota, o un interno non in elenco, usa quelle
generali. Il dialplan deve passare al webhook della chiamata il campo `dest` con l'interno che ha mandato il messaggio.
