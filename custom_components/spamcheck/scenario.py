"""Scenario vocale: risposta, frasi TTS, ascolto, trascrizione, mp3, chiusura."""

from __future__ import annotations

import asyncio
import logging
import secrets
import wave
from typing import Any
from urllib.parse import unquote

from aiohttp import web
from homeassistant.components import persistent_notification
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import get_url

from .ari_client import AriClient
from .contacts import find_name
from .const import (
    DEFAULT_HANGUP_DELAY,
    DEFAULT_HOST_HA,
    DEFAULT_PIPER_PORT,
    DEFAULT_SILENCE_SECONDS,
    DEFAULT_WHISPER_LANGUAGE,
    DEFAULT_WHISPER_PORT,
    DOMAIN,
    EVENT_TRANSCRIPT,
    OPT_HANGUP_DELAY,
    OPT_MP3_MEDIA,
    OPT_MUSIC_VOLUME,
    DEFAULT_MUSIC_VOLUME,
    OPT_MP3_PATH,
    OPT_PHRASE_1,
    OPT_PHRASE_2,
    OPT_PIPER_HOST,
    OPT_PIPER_PORT,
    OPT_PIPER_VOICE,
    OPT_SILENCE_SECONDS,
    OPT_WHISPER_HOST,
    OPT_WHISPER_LANGUAGE,
    OPT_WHISPER_PORT,
)
from .rtp_capture import SPEECH_RMS, open_listener, pcm_rms
from .wyoming import SttStream, mp3_to_wav_8k, pcm_to_wav_8k, tts_pcm

_LOGGER = logging.getLogger(__name__)

AUDIO_STORE = f"{DOMAIN}_audio"
ASTERISK_PREFIX = "asterisk:"
LOCAL_MEDIA_PREFIX = "media-source://media_source/local/"
HA_MEDIA_DIR = "/media/"
AUDIO_TTL = 300  # secondi di validità di un audio generato


class SpamCheckAudioView(HomeAssistantView):
    """Serve ad Asterisk i file audio generati (WAV) tramite un token casuale."""

    url = "/api/spamcheck/audio/{token}"
    name = "api:spamcheck:audio"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    async def get(self, request: web.Request, token: str) -> web.Response:
        store: dict[str, bytes] = self._hass.data.get(AUDIO_STORE, {})
        audio = store.get(token.removesuffix(".wav"))
        if audio is None:
            return web.Response(status=404)
        return web.Response(body=audio, content_type="audio/wav")


def register_audio_view(hass: HomeAssistant) -> None:
    """Registra la vista HTTP una sola volta."""
    if hass.data.get(f"{DOMAIN}_view"):
        return
    hass.http.register_view(SpamCheckAudioView(hass))
    hass.data[f"{DOMAIN}_view"] = True


def _serve_audio(hass: HomeAssistant, wav: bytes) -> str:
    """Memorizza il WAV e restituisce l'URL da cui Asterisk lo scarica."""
    store: dict[str, bytes] = hass.data.setdefault(AUDIO_STORE, {})
    token = secrets.token_urlsafe(16)
    store[token] = wav

    async def _expire() -> None:
        await asyncio.sleep(AUDIO_TTL)
        store.pop(token, None)

    hass.async_create_background_task(_expire(), "spamcheck_audio_expire")
    base = get_url(hass, allow_external=False)
    return f"{base}/api/spamcheck/audio/{token}.wav"


async def _say(
    hass: HomeAssistant, client: AriClient, channel_id: str, text: str, opts: dict[str, Any]
) -> None:
    pcm, rate = await tts_pcm(
        opts.get(OPT_PIPER_HOST, DEFAULT_HOST_HA),
        int(opts.get(OPT_PIPER_PORT, DEFAULT_PIPER_PORT)),
        text,
        opts.get(OPT_PIPER_VOICE, ""),
    )
    wav = await pcm_to_wav_8k(pcm, rate)
    url = _serve_audio(hass, wav)
    await client.play_and_wait(channel_id, url)


MAX_LISTEN_SECONDS = 30  # durata massima dell'ascolto del chiamante
INITIAL_WAIT_SECONDS = 10  # attesa massima del primo suono prima di chiudere l'ascolto


def _save_debug_wav(path: str, pcm16k: bytes) -> None:
    """Salva l'audio catturato in un WAV 16 kHz mono, per ascoltarlo."""
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(pcm16k)


async def _listen(
    hass: HomeAssistant, client: AriClient, channel_id: str, opts: dict[str, Any]
) -> str:
    """Ascolta il chiamante via RTP e manda l'audio a Whisper mentre parla.

    Prima del primo suono aspetta INITIAL_WAIT_SECONDS; dopo, si ferma al silenzio
    impostato. Non supera mai MAX_LISTEN_SECONDS.
    """
    silence_limit = int(opts.get(OPT_SILENCE_SECONDS, DEFAULT_SILENCE_SECONDS))
    stt = SttStream(
        opts.get(OPT_WHISPER_HOST, DEFAULT_HOST_HA),
        int(opts.get(OPT_WHISPER_PORT, DEFAULT_WHISPER_PORT)),
        opts.get(OPT_WHISPER_LANGUAGE, DEFAULT_WHISPER_LANGUAGE),
    )
    transport, protocol, port = await open_listener()
    ext_id: str | None = None
    bridge_id: str | None = None
    captured = bytearray()
    sent = 0
    try:
        await stt.start()
        ext_id, bridge_id = await client.start_capture(channel_id, DEFAULT_HOST_HA, port)
        loop = asyncio.get_running_loop()
        started = last_speech = loop.time()
        heard = False
        while loop.time() - started < MAX_LISTEN_SECONDS:
            limit = silence_limit if heard else INITIAL_WAIT_SECONDS
            try:
                frame = await asyncio.wait_for(protocol.frames.get(), 1)
            except asyncio.TimeoutError:
                if loop.time() - last_speech >= limit:
                    break
                continue
            captured += frame
            sent += 1
            await stt.send(frame)
            if pcm_rms(frame) > SPEECH_RMS:
                heard = True
                last_speech = loop.time()
            elif loop.time() - last_speech >= limit:
                break
        return await stt.finish()
    finally:
        _LOGGER.warning(
            "SpamCheck: ascolto su %s concluso, pacchetti UDP ricevuti=%d, blocchi audio=%d",
            channel_id,
            protocol.packets,
            sent,
        )
        transport.close()
        await client.stop_capture(ext_id, bridge_id)
        await stt.close()
        if captured:
            try:
                await hass.async_add_executor_job(
                    _save_debug_wav,
                    hass.config.path("spamcheck_last_call.wav"),
                    bytes(captured),
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("SpamCheck: impossibile salvare l'audio di debug: %s", err)


async def run_scenario(
    hass: HomeAssistant,
    entry: ConfigEntry,
    client: AriClient,
    channel_id: str,
    caller_number: str = "",
) -> None:
    """Esegue lo scenario completo su una chiamata."""
    opts = entry.options
    try:
        await client.answer(channel_id)

        phrase_1 = (opts.get(OPT_PHRASE_1, "") or "").strip()
        if phrase_1:
            await _say(hass, client, channel_id, phrase_1, opts)

        text = await _listen(hass, client, channel_id, opts)
        _LOGGER.warning("SpamCheck: trascrizione su %s: %s", channel_id, text)
        hass.bus.async_fire(EVENT_TRANSCRIPT, {"channel_id": channel_id, "text": text})
        caller_name = find_name(hass, caller_number) if caller_number else None
        caller_label = (
            f"{caller_name} ({caller_number})" if caller_name else (caller_number or "sconosciuto")
        )
        persistent_notification.async_create(
            hass,
            f"Chiamante: {caller_label}\n\nTesto: \"{text or '(nessun testo riconosciuto)'}\"",
            title="SpamCheck: messaggio ricevuto",
            notification_id=f"spamcheck_{channel_id}",
        )

        phrase_2 = (opts.get(OPT_PHRASE_2, "") or "").strip()
        if phrase_2:
            await _say(hass, client, channel_id, phrase_2, opts)

        mp3_path = (opts.get(OPT_MP3_PATH, "") or "").strip()
        media = opts.get(OPT_MP3_MEDIA) or {}
        content_id = media.get("media_content_id", "") if isinstance(media, dict) else ""
        if not mp3_path and content_id.startswith(LOCAL_MEDIA_PREFIX):
            # File scelto dai Media di Home Assistant (cartella local -> /media)
            mp3_path = HA_MEDIA_DIR + unquote(content_id[len(LOCAL_MEDIA_PREFIX):])
        if mp3_path.startswith(ASTERISK_PREFIX):
            # File mp3 già sul server Asterisk (modulo format_mp3), nome senza estensione
            sound = mp3_path[len(ASTERISK_PREFIX):]
            await client.play_and_wait(channel_id, f"sound:{sound}")
        elif mp3_path:
            wav = await mp3_to_wav_8k(mp3_path, int(opts.get(OPT_MUSIC_VOLUME, DEFAULT_MUSIC_VOLUME)))
            url = _serve_audio(hass, wav)
            await client.play_and_wait(channel_id, url)

        await asyncio.sleep(int(opts.get(OPT_HANGUP_DELAY, DEFAULT_HANGUP_DELAY)))
        await client.hangup(channel_id)
    except asyncio.CancelledError:
        raise
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("SpamCheck: scenario interrotto su %s: %s", channel_id, err)
        try:
            await client.hangup(channel_id)
        except Exception:  # noqa: BLE001
            pass
