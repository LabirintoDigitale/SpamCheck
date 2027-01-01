"""Costanti per l'integrazione SpamCheck."""

DOMAIN = "spamcheck"

# Connessione ARI (config flow)
CONF_HOST = "host"
CONF_PORT = "port"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_USE_SSL = "use_ssl"
CONF_APP_NAME = "app_name"

DEFAULT_PORT = 8088
DEFAULT_APP_NAME = "spamcheck"
DEFAULT_TIMEOUT = 60  # secondi prima che una chiamata non gestita venga chiusa

# Opzioni (scenario vocale)
OPT_AUTO_ANSWER = "auto_answer"
OPT_PIPER_HOST = "piper_host"
OPT_PIPER_PORT = "piper_port"
OPT_PIPER_VOICE = "piper_voice"
OPT_WHISPER_HOST = "whisper_host"
OPT_WHISPER_PORT = "whisper_port"
OPT_WHISPER_LANGUAGE = "whisper_language"
OPT_PHRASE_1 = "phrase_1"
OPT_PHRASE_2 = "phrase_2"
OPT_PHRASE_TRANSFER = "phrase_transfer"  # frase iniziale per chiamate passate dal 333
# Frasi proprie di chi manda SPAM:numero: elenco di {"ext": interno, "phrase_1": ..., "phrase_2": ...}
OPT_PHRASES_EXT = "phrases_ext"
ORIGIN_TRANSFER = "transfer"  # valore di "origin" inviato dal dialplan per le chiamate dal 333
OPT_SILENCE_SECONDS = "silence_seconds"
OPT_MP3_PATH = "mp3_path"
OPT_MP3_MEDIA = "mp3_media"
# Volume della musica sentita al telefono, da 0 a 100 (100 = volume originale del file)
OPT_MUSIC_VOLUME = "music_volume"
DEFAULT_MUSIC_VOLUME = 100
MIN_MUSIC_VOLUME = 0
MAX_MUSIC_VOLUME = 100
# Notes: per i numeri in lista (anche interni) frasi e silenzio propri, poi riaggancio
OPT_NOTES_NUMBERS = "notes_numbers"
OPT_NOTES_PHRASE_1 = "notes_phrase_1"
OPT_NOTES_PHRASE_2 = "notes_phrase_2"
OPT_NOTES_SILENCE = "notes_silence"
# Lista di attività (entità todo.*) in cui inserire le note; vuota = nessuna
OPT_NOTES_TODO = "notes_todo"
# JAIL: numeri bloccati (anche con il messaggio JAIL:numero) e cosa fare quando chiamano
OPT_JAIL_NUMBERS = "jail_numbers"
OPT_JAIL_ACTION = "jail_action"
JAIL_REJECT = "reject"  # chiamata rifiutata subito
JAIL_SPAM = "spam"  # chiamata passata a SpamCheck come SPAM
DEFAULT_JAIL_ACTION = JAIL_REJECT
# Display dei telefoni mentre squillano: nome dalla rubrica o esito del controllo spam,
# e Alert-Info (suoneria) per i numeri spam o sospetti; vuoto = nessun header
OPT_DISPLAY_NAME = "display_name"
OPT_ALERT_SPAM = "alert_spam"
OPT_ALERT_SUSPECT = "alert_suspect"
DEFAULT_NOTES_SILENCE = 3
MIN_NOTES_SILENCE = 1
MAX_NOTES_SILENCE = 30
OPT_HANGUP_DELAY = "hangup_delay"
# Dopo la musica: "hangup" riattacca, "voicemail" manda la chiamata alla segreteria
OPT_AFTER_MUSIC = "after_music"
# Chiamate normali che non rispondono: passano a SpamCheck dopo N secondi di squillo
OPT_NORMAL_TO_SPAM = "normal_to_spam"
OPT_NORMAL_DELAY = "normal_delay"
AFTER_MUSIC_HANGUP = "hangup"
AFTER_MUSIC_VOICEMAIL = "voicemail"
# Controllo spam dei numeri che chiamano il centralino (solo quelli senza nome): servizio e chiavi
OPT_REP_PROVIDER = "rep_provider"
OPT_IPQS_KEY = "ipqs_key"
OPT_TELLOWS_PARTNER = "tellows_partner"
OPT_TELLOWS_KEY = "tellows_key"
REP_OFF = "off"
REP_IPQS = "ipqs"
REP_TELLOWS = "tellows"
# Interni (separati da virgola) che ricevono un SIP MESSAGE con il testo della chiamata.
# Formato per ogni voce: "411" (chan_sip) oppure "PJSIP/9901" per gli endpoint PJSIP.
OPT_NOTIFY_EXTENSIONS = "notify_extensions"
# Utente AMI dedicato ai messaggi (permesso solo write = originate su Asterisk)
OPT_AMI_USER = "ami_user"
OPT_AMI_SECRET = "ami_secret"
DEFAULT_AMI_USER = "spamcheck-ami"
DEFAULT_AMI_PORT = 5038

DEFAULT_HOST_HA = "192.168.1.6"  # IP di Home Assistant, dove girano Piper e Whisper
DEFAULT_PIPER_PORT = 10200
DEFAULT_WHISPER_PORT = 10330
DEFAULT_WHISPER_LANGUAGE = "it"
DEFAULT_SILENCE_SECONDS = 2
DEFAULT_HANGUP_DELAY = 5
DEFAULT_NORMAL_DELAY = 25
MIN_NORMAL_DELAY = 5
MAX_NORMAL_DELAY = 120
MAX_HANGUP_DELAY = 180
DEFAULT_AFTER_MUSIC = "hangup"

# AudioSocket: porta TCP su cui Asterisk manda l'audio delle chiamate
DEFAULT_AUDIOSOCKET_PORT = 9093
# Webhook che il dialplan chiama prima di AudioSocket, con UUID e numero del chiamante.
# È un segreto: va scritto uguale nel dialplan.
WEBHOOK_ID = "spamcheck_call_k7x9q2"
# Webhook per i messaggi inoltrati dal dialplan (SIP MESSAGE letti da Asterisk)
WEBHOOK_MSG_ID = "spamcheck_msg_w7p3k1"
# Webhook per le chiamate ricevute sul centralino (registrate dal dialplan)
WEBHOOK_LOG_ID = "spamcheck_log_v3q8b5"

# Evento HA emesso per ogni chiamata entrata in Stasis
EVENT_CALL = "spamcheck_call"
# Evento HA con il testo riconosciuto dallo scenario vocale
EVENT_TRANSCRIPT = "spamcheck_transcript"

# Servizi
SERVICE_ANSWER = "answer"
SERVICE_HANGUP = "hangup"
SERVICE_PLAY = "play"
