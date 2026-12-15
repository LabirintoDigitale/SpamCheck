"""Costanti per l'integrazione SpamCheck."""

DOMAIN = "spamcheck"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_USE_SSL = "use_ssl"
CONF_APP_NAME = "app_name"

DEFAULT_PORT = 8088
DEFAULT_APP_NAME = "spamcheck"
DEFAULT_TIMEOUT = 60  # secondi prima che una chiamata non gestita venga chiusa

# Evento HA emesso per ogni chiamata entrata in Stasis
EVENT_CALL = "spamcheck_call"

# Servizi
SERVICE_ANSWER = "answer"
SERVICE_HANGUP = "hangup"
SERVICE_PLAY = "play"
