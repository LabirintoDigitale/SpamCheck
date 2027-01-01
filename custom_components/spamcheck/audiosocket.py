"""Scenario vocale con AudioSocket: l'audio della chiamata arriva da Asterisk via TCP.

Flusso:
1. Il dialplan chiama il webhook `WEBHOOK_ID` con UUID e numero del chiamante.
2. Il dialplan esegue `AudioSocket(UUID, host:porta)`: Asterisk apre la connessione TCP.
3. Lo scenario: frase 1 -> ascolto del chiamante verso Whisper -> notifica -> frase 2
   -> mp3 -> attesa -> chiusura (messaggio 0x00, poi il dialplan riattacca).
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import logging
import re
import struct
import time
import uuid as uuid_lib
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote

from aiohttp import web
from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .audiosocket_proto import (
    FRAME_BYTES,
    FRAME_INTERVAL,
    KIND_HANGUP,
    KIND_UUID,
    pump_audio,
    read_message,
    send_message,
    sender,
)
from .ami_client import AmiError, ami_target, send_message_via_dialplan
from .const import (
    CONF_HOST,
    DEFAULT_AMI_PORT,
    DEFAULT_AMI_USER,
    OPT_AMI_SECRET,
    OPT_AMI_USER,
    AFTER_MUSIC_VOICEMAIL,
    DEFAULT_AFTER_MUSIC,
    DEFAULT_HANGUP_DELAY,
    DEFAULT_HOST_HA,
    DEFAULT_PIPER_PORT,
    DEFAULT_SILENCE_SECONDS,
    DEFAULT_WHISPER_LANGUAGE,
    DEFAULT_WHISPER_PORT,
    DOMAIN,
    EVENT_TRANSCRIPT,
    OPT_AFTER_MUSIC,
    OPT_HANGUP_DELAY,
    OPT_MP3_MEDIA,
    OPT_MUSIC_VOLUME,
    DEFAULT_MUSIC_VOLUME,
    OPT_NOTES_NUMBERS,
    OPT_NOTES_PHRASE_1,
    OPT_NOTES_PHRASE_2,
    OPT_NOTES_SILENCE,
    OPT_NOTES_TODO,
    DEFAULT_NOTES_SILENCE,
    OPT_NOTIFY_EXTENSIONS,
    OPT_MP3_PATH,
    OPT_PHRASE_1,
    OPT_PHRASE_2,
    OPT_PHRASE_TRANSFER,
    ORIGIN_TRANSFER,
    OPT_PIPER_HOST,
    OPT_PIPER_PORT,
    OPT_PIPER_VOICE,
    OPT_SILENCE_SECONDS,
    OPT_WHISPER_HOST,
    OPT_WHISPER_LANGUAGE,
    OPT_WHISPER_PORT,
)
from .rtp_capture import SPEECH_RMS, Upsampler2x, pcm_rms
from homeassistant.util import dt as dt_util

from .calls_log import _digits, _phonebook_names
from .display import display_info
from .jail import jail_action, update_jail
from .phrases import extension_key, phrases_for
from .notes_log import NOTES_KEY
from .wyoming import SttStream, mp3_stream, tts_stream

_LOGGER = logging.getLogger(__name__)

MAX_LISTEN_SECONDS = 40  # durata massima dell'ascolto
PAUSE_SECONDS = 0.6  # pausa che chiude un pezzo di parlato, da trascrivere subito
MAX_PIECE_SECONDS = 30.0  # durata massima di un pezzo: oltre, si chiude anche senza pausa
FRAME_SECONDS = 0.02  # durata di un frame audio ricevuto da Asterisk
PREROLL_SECONDS = 1.0  # audio appena prima della soglia della voce, mandato a Whisper per non perdere l'inizio
PLAY_TIMEOUT = 300  # limite di sicurezza per la riproduzione di una frase o di un file
INITIAL_WAIT_SECONDS = 10  # attesa massima del primo suono
LISTEN_GRACE_SECONDS = 3  # all'inizio dell'ascolto il silenzio non chiude la frase, per questi secondi
PENDING_TTL = 60  # secondi di validità di una chiamata annunciata dal webhook
PENDING_KEY = f"{DOMAIN}_pending"
# Destinatario della trascrizione per chiamata (indicato da chi ha mandato SPAM:NUMERO)
DEST_KEY = "dest_by_call"
ORIGIN_KEY = "origin_by_call"  # come è arrivata la chiamata: da SPAM:numero o dal 333
_CALL_START: dict[str, float] = {}
# Chiamate in musica che accettano un messaggio: coda e interno che le ha girate (vuoto se non c'è)
_INTERRUPTS: dict[str, tuple[asyncio.Queue[str], str]] = {}
_INTERRUPTED: set[str] = set()  # chiamate interrotte da un messaggio: vanno in segreteria
_NOTES_CALLS: set[str] = set()  # chiamate Notes: alla fine riaggancio, mai segreteria
_DEBUG_PATH: str | None = None  # file di debug in /config, scritto a ogni passo


def _mark(call_id: str, label: str) -> None:
    """Registra un passo della chiamata con il tempo trascorso dall'inizio."""
    start = _CALL_START.setdefault(call_id, time.monotonic())
    elapsed = time.monotonic() - start
    _LOGGER.warning("SpamCheck: [%s +%.2f s] %s", call_id[:8], elapsed, label)
    if _DEBUG_PATH:
        try:
            with open(_DEBUG_PATH, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} [{call_id[:8]} +{elapsed:.2f} s] {label}\n")
        except OSError:
            pass
LOCAL_MEDIA_PREFIX = "media-source://media_source/local/"
HA_MEDIA_DIR = "/media/"


# ---- chiamate annunciate dal dialplan (webhook) ----


def remember_call(hass: HomeAssistant, call_id: str, caller: str) -> None:
    """Ricorda il chiamante di una chiamata, in attesa della connessione AudioSocket."""
    pending: dict[str, dict[str, Any]] = hass.data.setdefault(PENDING_KEY, {})
    now = time.monotonic()
    for key in [k for k, v in pending.items() if now - v["ts"] > PENDING_TTL]:
        pending.pop(key, None)
    pending[call_id] = {"caller": caller, "ts": now}


def _take_call(hass: HomeAssistant, call_id: str) -> str:
    info = hass.data.get(PENDING_KEY, {}).pop(call_id, None)
    return info["caller"] if info else ""


async def webhook_call(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
    """Riceve dal dialplan UUID e numero del chiamante, prima della connessione AudioSocket.

    Risponde con cosa fare dopo la musica ("hangup" o "voicemail"), che il dialplan legge
    con CURL() e usa quando AudioSocket termina.
    """
    data = await request.post() if request.method == "POST" else request.query
    call_id = str(data.get("uuid", "")).strip()
    caller = str(data.get("caller", "")).strip()
    dest = str(data.get("dest", "")).strip()
    origin = str(data.get("origin", "")).strip()
    entries = hass.config_entries.async_entries(DOMAIN)
    if "display" in data:
        # Prima del Dial: "nome|Alert-Info" per il display e la suoneria dei telefoni
        options = entries[0].options if entries else {}
        name, alert = await display_info(
            hass, options, str(data.get("display", "")), str(data.get("nome", ""))
        )
        return web.Response(text=f"{name}|{alert}")
    if "jail_check" in data:
        # Chiamata in arrivo: "reject" o "spam" se il numero è in JAIL, "notes" se è nella
        # lista Notes (risposta subito, senza squillo), vuoto altrimenti. JAIL ha la precedenza.
        options = entries[0].options if entries else {}
        caller_check = str(data.get("jail_check", ""))
        action = jail_action(options, caller_check)
        if not action and is_notes_caller(options, caller_check):
            action = "notes"
        if action:
            _LOGGER.warning("SpamCheck: %s chiama, azione %s", caller_check, action)
        return web.Response(text=action)
    for key, add in (("jail_add", True), ("jail_del", False)):
        if key in data and entries:
            number = str(data.get(key, "")).strip()[:40]
            changed = update_jail(hass, entries[0], number, add)
            sender = str(data.get("from", "")).strip()[:80]
            _LOGGER.warning(
                "SpamCheck: JAIL %s %s da %s%s",
                number,
                "aggiunto" if add else "tolto",
                sender or "sconosciuto",
                "" if changed else " (nessuna modifica)",
            )
            return web.Response(text="ok")
    if str(data.get("fine", "")).strip() == "1":
        # Chiamata terminata: segreteria se è stata interrotta da un messaggio
        if call_id in _INTERRUPTED:
            _INTERRUPTED.discard(call_id)
            return web.Response(text=AFTER_MUSIC_VOICEMAIL)
        if call_id in _NOTES_CALLS:
            # Notes: dopo la frase 2 si riaggancia sempre, niente segreteria
            _NOTES_CALLS.discard(call_id)
            return web.Response(text="hangup")
        entries = hass.config_entries.async_entries(DOMAIN)
        options = entries[0].options if entries else {}
        mode = options.get(OPT_AFTER_MUSIC, DEFAULT_AFTER_MUSIC)
        return web.Response(text=mode if mode == AFTER_MUSIC_VOICEMAIL else "hangup")
    if call_id:
        remember_call(hass, call_id, caller)
        if dest:
            # Destinatario della trascrizione, indicato da chi ha mandato SPAM:NUMERO
            hass.data.setdefault(DOMAIN, {}).setdefault(DEST_KEY, {})[call_id] = dest
        if origin:
            # "transfer" se la chiamata è passata dal 333, altrimenti "spam"
            hass.data.setdefault(DOMAIN, {}).setdefault(ORIGIN_KEY, {})[call_id] = origin
    entries = hass.config_entries.async_entries(DOMAIN)
    options = entries[0].options if entries else {}
    mode = options.get(OPT_AFTER_MUSIC, DEFAULT_AFTER_MUSIC)
    return web.Response(text=mode if mode == AFTER_MUSIC_VOICEMAIL else "hangup")


def _call_for_message(sender: str) -> str | None:
    """Chiamata in cui leggere il messaggio: la più recente girata da quell'interno.

    Altrimenti la più recente che non è di nessun interno (333 o chiamate normali): le
    chiamate girate da un altro telefono non si toccano.
    """
    key = extension_key(sender)
    for wanted in (key, "") if key else ("",):
        for call_id in reversed(_INTERRUPTS):
            if _INTERRUPTS[call_id][1] == wanted:
                return call_id
    return None


async def webhook_message(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
    """Riceve dal dialplan un SIP MESSAGE letto da Asterisk: lo notifica e lo legge nella chiamata in corso.

    Non va agli altri interni: è la risposta di un telefono alla sua chiamata.
    """
    sender = str(request.query.get("from", "")).strip()[:80]
    text = str(request.query.get("text", "")).strip()[:1000]
    if not text:
        return web.Response(text="testo mancante", status=400)
    persistent_notification.async_create(
        hass,
        f"Da: {sender or 'sconosciuto'}\n\nMessaggio: \"{text}\"",
        title="SpamCheck: messaggio dall'app",
        notification_id=f"spamcheck_msg_{uuid_lib.uuid4().hex}",
    )
    call_id = _call_for_message(sender)
    if call_id:
        _INTERRUPTS[call_id][0].put_nowait(text)
    return web.Response(text="ok")


# ---- server TCP ----


async def handle_connection(
    hass: HomeAssistant,
    entry: ConfigEntry,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """Gestisce una chiamata: legge l'UUID, poi esegue lo scenario."""
    global _DEBUG_PATH
    _DEBUG_PATH = hass.config.path("spamcheck_debug.log")
    call_id = ""
    try:
        kind, payload = await read_message(reader)
        if kind != KIND_UUID or len(payload) != 16:
            _LOGGER.warning("SpamCheck: primo messaggio AudioSocket non valido")
            return
        call_id = str(uuid_lib.UUID(bytes=payload))
        _CALL_START[call_id] = time.monotonic()  # ogni chiamata riparte da zero
        _mark(call_id, "chiamata iniziata")
        caller = _take_call(hass, call_id)
        queue: asyncio.Queue[bytes] = asyncio.Queue()
        out_queue: asyncio.Queue[bytes] = asyncio.Queue()
        ended = asyncio.Event()
        pump = asyncio.create_task(pump_audio(reader, queue, ended))
        # Invio continuo ad Asterisk (silenzio o frasi), altrimenti chiude dopo 2 secondi
        send_task = asyncio.create_task(sender(writer, out_queue, ended))
        origin = hass.data.get(DOMAIN, {}).get(ORIGIN_KEY, {}).pop(call_id, "")
        try:
            await _scenario(hass, entry, out_queue, queue, ended, call_id, caller, origin)
        finally:
            ended.set()
            send_task.cancel()
            pump.cancel()
            try:
                await send_message(writer, KIND_HANGUP)
            except (ConnectionError, OSError):
                pass
    except asyncio.CancelledError:
        _LOGGER.warning("SpamCheck: chiamata %s annullata", call_id)
        raise
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning(
            "SpamCheck: chiamata %s interrotta: %s: %r",
            call_id,
            type(err).__name__,
            err,
            exc_info=True,
        )
    finally:
        if call_id:
            _mark(call_id, "fine connessione")
        _CALL_START.pop(call_id, None)
        writer.close()


# ---- scenario ----


def _text(opts: dict[str, Any], key: str) -> str:
    return (opts.get(key, "") or "").strip()


def _frame_sink(out_queue: asyncio.Queue[bytes]) -> tuple[Any, Any]:
    """Crea (sink, flush): il sink riceve audio a 8 kHz e lo spezza in frame da 20 ms in coda."""
    buffer = bytearray()

    async def sink(chunk: bytes) -> None:
        buffer.extend(chunk)
        while len(buffer) >= FRAME_BYTES:
            out_queue.put_nowait(bytes(buffer[:FRAME_BYTES]))
            del buffer[:FRAME_BYTES]

    def flush() -> None:
        if buffer:
            out_queue.put_nowait(bytes(buffer).ljust(FRAME_BYTES, b"\x00"))
            buffer.clear()

    return sink, flush


async def _wait_drained(out_queue: asyncio.Queue[bytes], ended: asyncio.Event) -> None:
    """Attende che la coda si svuoti, cioè che l'audio sia uscito tutto sulla linea."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + PLAY_TIMEOUT
    # Se la chiamata finisce, la coda non si svuota più: si smette subito
    while not out_queue.empty() and loop.time() < deadline and not ended.is_set():
        await asyncio.sleep(FRAME_INTERVAL)


async def _say(
    out_queue: asyncio.Queue[bytes], text: str, opts: dict[str, Any], ended: asyncio.Event
) -> None:
    frames = await _synthesize(opts, text)
    while not frames.empty():
        out_queue.put_nowait(frames.get_nowait())
    await _wait_drained(out_queue, ended)
    _LOGGER.warning("SpamCheck: riproduzione della frase completata")


async def _play_file(
    out_queue: asyncio.Queue[bytes], path: str, ended: asyncio.Event, volume: int = 100
) -> None:
    """Riproduce un file audio in streaming: ffmpeg lo converte mentre viene inviato."""
    sink, flush = _frame_sink(out_queue)
    try:
        produced = await mp3_stream(path, sink, volume)
    except BaseException as err:
        _LOGGER.warning(
            "SpamCheck: riproduzione file %s terminata con %s: %r",
            path,
            type(err).__name__,
            err,
        )
        raise
    flush()
    _LOGGER.warning(
        "SpamCheck: file audio in streaming: %d byte a 8 kHz (%.1f s), volume %d",
        produced,
        produced / 16000,
        volume,
    )
    await _wait_drained(out_queue, ended)
    _LOGGER.warning("SpamCheck: riproduzione del file completata")


def _mp3_path(opts: dict[str, Any]) -> str:
    """Percorso del file audio da riprodurre (testo libero o file scelto dai Media)."""
    path = _text(opts, OPT_MP3_PATH)
    if path:
        return path
    media = opts.get(OPT_MP3_MEDIA) or {}
    content_id = media.get("media_content_id", "") if isinstance(media, dict) else ""
    if content_id.startswith(LOCAL_MEDIA_PREFIX):
        return HA_MEDIA_DIR + unquote(content_id[len(LOCAL_MEDIA_PREFIX) :])
    return ""


async def _listen(
    queue: asyncio.Queue[bytes],
    ended: asyncio.Event,
    opts: dict[str, Any],
    mark: Callable[[str], None],
) -> list[asyncio.Task[str]]:
    """Ascolta il chiamante e manda a Whisper i pezzi di parlato, uno per pausa.

    Non aspetta le trascrizioni: restituisce i task in ordine, così lo scenario
    può far partire la frase 2 e la musica mentre Whisper lavora.
    Il tempo si conta sull'audio ricevuto e non sull'orologio.
    """
    silence_limit = int(opts.get(OPT_SILENCE_SECONDS, DEFAULT_SILENCE_SECONDS))
    whisper_host = opts.get(OPT_WHISPER_HOST, DEFAULT_HOST_HA)
    whisper_port = int(opts.get(OPT_WHISPER_PORT, DEFAULT_WHISPER_PORT))
    language = opts.get(OPT_WHISPER_LANGUAGE, DEFAULT_WHISPER_LANGUAGE)
    # Scarta l'audio arrivato durante le frasi: si ascolta solo da adesso in poi
    while not queue.empty():
        queue.get_nowait()
    upsampler = Upsampler2x()
    tasks: list[asyncio.Task[str]] = []
    stt: SttStream | None = None  # pezzo in corso: aperto solo quando si parla
    clock = 0.0  # secondi di audio ricevuto
    last_speech = 0.0
    piece_start = 0.0  # inizio del pezzo in corso
    heard = False
    preroll: collections.deque[bytes] = collections.deque(
        maxlen=max(1, round(PREROLL_SECONDS / FRAME_SECONDS))
    )
    window_peak = 0.0  # livello massimo nell'ultimo intervallo di 2 s (solo per il log)
    window_start = 0.0

    async def send_piece(segment: SttStream, number: int) -> str:
        mark(f"pezzo {number} inviato a Whisper ({segment.chunks} blocchi)")
        text = (await segment.finish()).strip()
        if is_noise_transcript(text):
            mark(f"pezzo {number} scartato: trascrizione non valida ({len(text)} caratteri)")
            return ""
        mark(f"pezzo {number} trascritto: {len(text)} caratteri")
        return text

    try:
        while clock < MAX_LISTEN_SECONDS and not ended.is_set():
            limit = silence_limit if heard else INITIAL_WAIT_SECONDS
            try:
                pcm8k = await asyncio.wait_for(queue.get(), 1)
            except asyncio.TimeoutError:
                clock += 1.0
                if clock >= LISTEN_GRACE_SECONDS and clock - last_speech >= limit:
                    break
                continue
            clock += FRAME_SECONDS
            samples = struct.unpack(f"<{len(pcm8k) // 2}h", pcm8k[: len(pcm8k) // 2 * 2])
            frame16k = struct.pack(f"<{2 * len(samples)}h", *upsampler.process(list(samples)))
            level = pcm_rms(frame16k)
            window_peak = max(window_peak, level)
            if clock - window_start >= 2.0:
                mark(f"livello audio: picco {window_peak:.0f} in 2 s (soglia voce {SPEECH_RMS})")
                window_peak = 0.0
                window_start = clock
            if level > SPEECH_RMS:
                if not heard:
                    mark("primo suono del chiamante")
                heard = True
                last_speech = clock
                if stt is None:
                    stt = SttStream(whisper_host, whisper_port, language)
                    await stt.start()
                    # Prima mando l'audio di poco prima della soglia, così c'è anche l'inizio
                    for early in preroll:
                        await stt.send(early)
                    preroll.clear()
                    piece_start = clock - PREROLL_SECONDS
                await stt.send(frame16k)
            elif stt is not None:
                await stt.send(frame16k)  # silenzio dentro il pezzo
            else:
                preroll.append(frame16k)  # silenzio prima del parlato: tengo solo gli ultimi istanti
            # Pausa dopo il parlato: il pezzo parte verso Whisper in background
            if stt is not None and (
                clock - last_speech >= PAUSE_SECONDS or clock - piece_start >= MAX_PIECE_SECONDS
            ):
                mark("pausa: invio il pezzo a Whisper")
                segment, stt = stt, None
                tasks.append(asyncio.create_task(send_piece(segment, len(tasks) + 1)))
            if clock >= LISTEN_GRACE_SECONDS and clock - last_speech >= (
                silence_limit if heard else INITIAL_WAIT_SECONDS
            ):
                break
        if stt is not None:
            mark("ascolto chiuso, invio l'ultimo pezzo")
            segment, stt = stt, None
            tasks.append(asyncio.create_task(send_piece(segment, len(tasks) + 1)))
        return tasks
    finally:
        if stt is not None:
            await stt.close()


# Frasi che Whisper inventa su rumore o silenzio (si vedono nei log dell'add-on).
_WHISPER_NOISE_PHRASES = (
    "sottotitoli",
    "qtss",
    "revisione a cura",
    "amara.org",
    "grazie per la visione",
)


def is_noise_transcript(text: str) -> bool:
    """True se la trascrizione è vuota o è una frase tipica del rumore inventata da Whisper."""
    cleaned = text.lower().strip(" .…,!?")
    if not cleaned:
        return True
    return any(phrase in cleaned for phrase in _WHISPER_NOISE_PHRASES)


def _parse_extensions(raw: str | None) -> list[tuple[str, str]]:
    """Converte "411, PJSIP/9901" in [("SIP", "411"), ("PJSIP", "9901")]."""
    result: list[tuple[str, str]] = []
    for item in (raw or "").replace(";", ",").split(","):
        item = item.strip()
        if not item:
            continue
        if "/" in item:
            tech, resource = item.split("/", 1)
            result.append((tech.strip().upper(), resource.strip()))
        else:
            result.append(("SIP", item))
    return result


async def _notify_extensions(
    hass: HomeAssistant,
    entry: ConfigEntry,
    call_id: str,
    caller: str,
    text: str,
    kind: str = "chiamata",
) -> None:
    """Invia il testo della chiamata come SIP MESSAGE agli interni configurati, via AMI."""
    dest = hass.data.get(DOMAIN, {}).get(DEST_KEY, {}).pop(call_id, "")
    targets = _parse_extensions(dest or entry.options.get(OPT_NOTIFY_EXTENSIONS, ""))
    if not targets:
        return
    secret = entry.options.get(OPT_AMI_SECRET, "")
    if not secret:
        _LOGGER.warning("SpamCheck: password AMI non impostata, messaggi interni non inviati")
        _mark(call_id, "messaggi interni non inviati: AMI non configurato")
        return
    user = entry.options.get(OPT_AMI_USER) or DEFAULT_AMI_USER
    host = entry.data.get(CONF_HOST, "")
    body = f"SpamCheck: {kind} da {caller or 'sconosciuto'}. Testo: {text or '(nessun testo riconosciuto)'}"
    for tech, resource in targets:
        target = ami_target(tech, resource)
        try:
            await send_message_via_dialplan(host, DEFAULT_AMI_PORT, user, secret, target, body)
            _LOGGER.warning("SpamCheck: messaggio avviato verso %s (via AMI)", target)
        except (AmiError, OSError, asyncio.TimeoutError) as err:
            _LOGGER.warning(
                "SpamCheck: messaggio a %s non inviato: %s: %r", target, type(err).__name__, err
            )
    _mark(call_id, "messaggi interni inviati")


async def _deliver(
    hass: HomeAssistant,
    entry: ConfigEntry,
    call_id: str,
    caller: str,
    pieces: list[asyncio.Task[str]],
    kind: str = "chiamata",
) -> None:
    """Aspetta le trascrizioni dei pezzi e pubblica il testo completo.

    `kind` è "chiamata" per lo scenario normale, "nota" per Notes.
    """
    texts: list[str] = []
    for task in pieces:
        try:
            texts.append(await task)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("SpamCheck: pezzo non trascritto: %s: %r", type(err).__name__, err)
    text = " ".join(t for t in texts if t)
    _LOGGER.warning("SpamCheck: Whisper ha risposto (%d pezzi): %r", len(pieces), text)
    _mark(call_id, "trascrizione pronta")
    _LOGGER.warning("SpamCheck: trascrizione su %s: %s", call_id, text)
    hass.bus.async_fire(EVENT_TRANSCRIPT, {"channel_id": call_id, "text": text})
    if kind == "nota":
        # Le note hanno un registro proprio, separato dalla cronologia delle chiamate SPAM
        notes = hass.data.get(DOMAIN, {}).get(NOTES_KEY)
        if notes is not None:
            await notes.async_add(caller, text)
    else:
        history = hass.data.get(DOMAIN, {}).get("history")
        if history is not None:
            await history.async_add(caller, text)
    persistent_notification.async_create(
        hass,
        f"Chiamante: {caller or 'sconosciuto'}\n\nTesto: \"{text or '(nessun testo riconosciuto)'}\"",
        title="SpamCheck: nota ricevuta" if kind == "nota" else "SpamCheck: messaggio ricevuto",
        notification_id=f"spamcheck_{call_id}",
    )
    if kind == "nota":
        # Notes: nessun messaggio SIP agli interni; la nota va nella lista di attività scelta
        hass.data.get(DOMAIN, {}).get(DEST_KEY, {}).pop(call_id, None)
        _mark(call_id, "Notes: messaggi interni non inviati")
        await _add_note_todo(hass, entry, call_id, caller, text)
        return
    await _notify_extensions(hass, entry, call_id, caller, text, kind=kind)


async def _add_note_todo(
    hass: HomeAssistant, entry: ConfigEntry, call_id: str, caller: str, text: str
) -> None:
    """Inserisce la nota come attività nella lista scelta nelle impostazioni Notes."""
    todo_entity = (entry.options.get(OPT_NOTES_TODO, "") or "").strip()
    if not todo_entity or not text:
        return
    who = _phonebook_names(hass).get(_digits(caller), "")
    who = f"{who} ({caller})" if who else (caller or "sconosciuto")
    now = dt_util.as_local(dt_util.utcnow())
    try:
        await hass.services.async_call(
            "todo",
            "add_item",
            {
                "item": text,
                "description": f"Nota da {who}, {now.strftime('%d/%m/%Y %H:%M')}",
            },
            target={"entity_id": todo_entity},
            blocking=True,
        )
        _mark(call_id, f"Notes: nota aggiunta a {todo_entity}")
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning(
            "SpamCheck: nota non aggiunta a %s: %s: %r", todo_entity, type(err).__name__, err
        )


# Cache delle frasi già sintetizzate: il testo è fisso, quindi Piper lavora una volta sola
_PHRASE_CACHE: dict[tuple[str, str, int, str, str], list[bytes]] = {}


async def _synthesize(opts: dict[str, Any], text: str) -> asyncio.Queue[bytes]:
    """Restituisce una coda con i frame da 20 ms della frase, sintetizzando solo la prima volta."""
    host = opts.get(OPT_PIPER_HOST, DEFAULT_HOST_HA)
    port = int(opts.get(OPT_PIPER_PORT, DEFAULT_PIPER_PORT))
    voice = opts.get(OPT_PIPER_VOICE, "")
    key = (host, voice, port, text, "")
    frames_list = _PHRASE_CACHE.get(key)
    if frames_list is None:
        frames: asyncio.Queue[bytes] = asyncio.Queue()
        sink, flush = _frame_sink(frames)
        try:
            produced = await tts_stream(host, port, text, voice, sink)
        except BaseException as err:
            _LOGGER.warning(
                "SpamCheck: sintesi Piper della frase terminata con %s: %r",
                type(err).__name__,
                err,
            )
            raise
        flush()
        frames_list = []
        while not frames.empty():
            frames_list.append(frames.get_nowait())
        _PHRASE_CACHE[key] = frames_list
        _LOGGER.warning(
            "SpamCheck: frase sintetizzata e messa in cache: %d byte a 8 kHz (%.1f s)",
            produced,
            produced / 16000,
        )
    out: asyncio.Queue[bytes] = asyncio.Queue()
    for frame in frames_list:
        out.put_nowait(frame)
    return out


def notes_numbers(raw: str | None) -> set[str]:
    """Numeri della lista Notes, separati da virgola, punto e virgola o a capo.

    Gli spazi dentro un numero sono ammessi: "+39 333 1234567" è un numero solo.
    """
    return {d for d in (_digits(p) for p in re.split(r"[,;\n]+", raw or "")) if d}


def is_notes_caller(opts: dict[str, Any], caller: str) -> bool:
    """Vero se il chiamante è nella lista Notes."""
    number = _digits(caller)
    return bool(number) and number in notes_numbers(opts.get(OPT_NOTES_NUMBERS, ""))


async def _play_prepared(
    out_queue: asyncio.Queue[bytes],
    prepared: asyncio.Task | None,
    ended: asyncio.Event,
    mark: Callable[[str], None],
) -> None:
    """Riproduce la frase 2 già sintetizzata durante l'ascolto."""
    if prepared is None or ended.is_set():
        return
    frames = await prepared
    mark("frase 2 pronta")
    while not frames.empty():
        out_queue.put_nowait(frames.get_nowait())
    mark("frase 2 inizio")
    await _wait_drained(out_queue, ended)
    mark("frase 2 fine")
    _LOGGER.warning("SpamCheck: riproduzione della frase 2 completata")


async def _notes_scenario(
    hass: HomeAssistant,
    entry: ConfigEntry,
    out_queue: asyncio.Queue[bytes],
    queue: asyncio.Queue[bytes],
    ended: asyncio.Event,
    call_id: str,
    caller: str,
    opts: dict[str, Any],
    mark: Callable[[str], None],
) -> None:
    """Notes: frase 1 propria, ascolto con il suo silenzio, frase 2 propria, riaggancio."""
    _NOTES_CALLS.add(call_id)
    mark(f"Notes: {caller} è in lista")
    phrase_1 = _text(opts, OPT_NOTES_PHRASE_1) or _text(opts, OPT_PHRASE_1)
    if phrase_1:
        mark("frase 1 Notes inizio")
        await _say(out_queue, phrase_1, opts, ended)
        mark("frase 1 Notes fine")
    phrase_2 = _text(opts, OPT_NOTES_PHRASE_2) or _text(opts, OPT_PHRASE_2)
    prepared = asyncio.create_task(_synthesize(opts, phrase_2)) if phrase_2 else None
    silence = int(opts.get(OPT_NOTES_SILENCE, DEFAULT_NOTES_SILENCE))
    try:
        mark(f"ascolto Notes inizio (silenzio {silence} s)")
        pieces = await _listen(queue, ended, {**opts, OPT_SILENCE_SECONDS: silence}, mark)
        await _play_prepared(out_queue, prepared, ended, mark)
    finally:
        if prepared is not None and not prepared.done():
            prepared.cancel()
    hass.async_create_background_task(
        _deliver(hass, entry, call_id, caller, pieces, kind="nota"),
        f"spamcheck_deliver_{call_id}",
    )
    mark("Notes: riaggancio")


async def _scenario(
    hass: HomeAssistant,
    entry: ConfigEntry,
    out_queue: asyncio.Queue[bytes],
    queue: asyncio.Queue[bytes],
    ended: asyncio.Event,
    call_id: str,
    caller: str,
    origin: str = "",
) -> None:
    opts = entry.options

    def mark(label: str) -> None:
        _mark(call_id, label)

    if is_notes_caller(opts, caller):
        await _notes_scenario(hass, entry, out_queue, queue, ended, call_id, caller, opts, mark)
        return

    # Frasi dell'interno che ha mandato SPAM:numero (dest), se ne ha di proprie
    requester = hass.data.get(DOMAIN, {}).get(DEST_KEY, {}).get(call_id, "")
    own_1, own_2 = phrases_for(opts, requester)
    if own_1 or own_2:
        mark(f"frasi dell'interno {requester}")

    phrase_1 = own_1 or _text(opts, OPT_PHRASE_1)
    if origin == ORIGIN_TRANSFER:
        # Chiamata passata dal 333: se è impostata, usa la sua frase iniziale
        phrase_1 = _text(opts, OPT_PHRASE_TRANSFER) or phrase_1
    if phrase_1:
        mark("frase 1 inizio")
        await _say(out_queue, phrase_1, opts, ended)
        mark("frase 1 fine")

    # La seconda frase si prepara mentre si ascolta, così parte subito dopo la trascrizione
    phrase_2 = own_2 or _text(opts, OPT_PHRASE_2)
    prepared = asyncio.create_task(_synthesize(opts, phrase_2)) if phrase_2 else None
    try:
        mark("ascolto inizio")
        pieces = await _listen(queue, ended, opts, mark)
        await _play_prepared(out_queue, prepared, ended, mark)
    finally:
        if prepared is not None and not prepared.done():
            prepared.cancel()

    # La trascrizione va avanti in background mentre si sentono la musica e il riaggancio
    hass.async_create_background_task(
        _deliver(hass, entry, call_id, caller, pieces), f"spamcheck_deliver_{call_id}"
    )

    path = _mp3_path(opts)
    hangup_delay = int(opts.get(OPT_HANGUP_DELAY, DEFAULT_HANGUP_DELAY))
    mark(
        f"prima della musica: chiamata {'chiusa' if ended.is_set() else 'attiva'}, "
        f"file {'impostato' if path else 'non impostato'}"
    )
    # Il conto alla rovescia parte dall'inizio della musica. Durante la musica e l'attesa
    # un messaggio ricevuto interrompe la chiamata: Piper legge il testo e va in segreteria.
    started = time.monotonic()
    deadline = started + hangup_delay
    interrupts: asyncio.Queue[str] = asyncio.Queue()
    _INTERRUPTS[call_id] = (interrupts, extension_key(requester))
    music: asyncio.Task | None = None
    if path and not ended.is_set():
        mark("file audio inizio")
        music_volume = int(opts.get(OPT_MUSIC_VOLUME, DEFAULT_MUSIC_VOLUME))
        music = asyncio.create_task(_play_file(out_queue, path, ended, music_volume))
    text: str | None = None
    try:
        while not ended.is_set():
            left = deadline - time.monotonic()
            if left <= 0:
                break
            getter = asyncio.create_task(interrupts.get())
            waiting: set[asyncio.Future] = {getter}
            if music is not None and not music.done():
                waiting.add(music)
            done, _ = await asyncio.wait(waiting, timeout=left, return_when=asyncio.FIRST_COMPLETED)
            if getter in done:
                text = getter.result()
                break
            getter.cancel()
            if not done:
                break  # tempo scaduto
            if music is not None and music.done():
                music.result()
                mark("file audio fine")
                music = None
    finally:
        _INTERRUPTS.pop(call_id, None)
    if music is not None and not music.done():
        music.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await music
        mark("musica fermata")
    if text is not None and not ended.is_set():
        mark(f"messaggio ricevuto, lo leggo e vado in segreteria: {text[:60]!r}")
        _INTERRUPTED.add(call_id)
        # La musica è già in coda, pronta da suonare: la svuoto, altrimenti continua
        while not out_queue.empty():
            out_queue.get_nowait()
        await _say(out_queue, text, opts, ended)
        return
    if not ended.is_set():
        mark("riaggancio")
