# SpamCheck

<p align="center">
  <img src="brand/icon.png" alt="SpamCheck" width="160">
</p>

Integrazione per Home Assistant (installabile da HACS) che riceve dalla centralina Asterisk le chiamate inoltrate, le segnala in Home Assistant e permette di rispondere, riprodurre un audio o chiuderle tramite servizi.

## Installazione da HACS

1. HACS → Integrazioni → menu ⋮ → **Repository personalizzati**
2. URL: `https://github.com/LabirintoDigitale/SpamCheck`, categoria **Integration**
3. Installa **SpamCheck**, riavvia Home Assistant
4. Impostazioni → Dispositivi e servizi → **Aggiungi integrazione** → SpamCheck

## Configurazione Asterisk

Abilita ARI in `ari.conf` e crea un utente con accesso all'applicazione:

```ini
[general]
enabled = yes
allowed_origins = *

[spamcheck]
type = user
read_only = no
password = <password-ari>
```

Abilita l'HTTP server in `http.conf` (porta predefinita 8088) e collega le chiamate inoltrate all'applicazione Stasis:

```
[from-spamcheck]
exten => _X.,1,NoOp(Inoltro da ${CALLERID(num)})
 same => n,Set(CALLERID(name)=INOLTRO ${CALLERID(name)})
 same => n,Stasis(spamcheck,forwarded)
 same => n,Hangup()
```

Il numero del chiamante non viene modificato: cambia solo il nome visualizzato, con il prefisso `INOLTRO`.

## Evento

Ogni chiamata in ingresso emette l'evento `spamcheck_call`:

```yaml
channel_id: "1703...."
caller_number: "0123456789"
caller_name: "INOLTRO Mario Rossi"
forwarded: true
```

Se nessuna automazione risponde o chiude la chiamata entro 60 secondi, l'integrazione la chiude automaticamente.

## Servizi

| Servizio | Campi | Azione |
|---|---|---|
| `spamcheck.answer` | `channel_id` | Risponde al canale |
| `spamcheck.play` | `channel_id`, `media` | Riproduce un media Asterisk (es. `sound:beep`) |
| `spamcheck.hangup` | `channel_id` | Chiude il canale |

## Esempio di automazione

```yaml
trigger:
  - platform: event
    event_type: spamcheck_call
action:
  - service: spamcheck.answer
    data:
      channel_id: "{{ trigger.event.data.channel_id }}"
  - service: spamcheck.play
    data:
      channel_id: "{{ trigger.event.data.channel_id }}"
      media: "sound:beep"
```

## Sviluppo

Ogni push su `main` crea automaticamente una nuova versione (tag `vX.Y.Z` e release GitHub) e aggiorna `manifest.json`.

## Licenza

Da definire.
