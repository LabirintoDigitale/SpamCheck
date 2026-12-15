"""Client minimale per l'Asterisk REST Interface (ARI)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import json
import logging
from typing import Any
import uuid

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DEFAULT_TIMEOUT

_LOGGER = logging.getLogger(__name__)

WAIT_TIMEOUT = 90


class AriError(Exception):
    """Errore generico ARI."""


class AriAuthError(AriError):
    """Credenziali ARI non valide."""


class AriConnectionError(AriError):
    """Impossibile contattare Asterisk."""


class AriClient:
    """Gestisce il WebSocket ARI e i comandi sui canali."""

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        port: int,
        username: str,
        password: str,
        use_ssl: bool,
        app_name: str,
        on_call: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        self._hass = hass
        self._session = async_get_clientsession(hass)
        http = "https" if use_ssl else "http"
        ws = "wss" if use_ssl else "ws"
        self._base = f"{http}://{host}:{port}/ari"
        self._ws_url = f"{ws}://{host}:{port}/ari/events?app={app_name}"
        self._auth = aiohttp.BasicAuth(username, password)
        self._on_call = on_call
        self._active: set[str] = set()
        self._tasks: set[asyncio.Task] = set()
        self._waiters: dict[str, asyncio.Future] = {}
        self._ws_task: asyncio.Task | None = None

    # ---- test connessione (usato dal config flow) ----

    async def async_get_info(self) -> dict[str, Any]:
        """Verifica credenziali e raggiungibilità di Asterisk."""
        try:
            async with self._session.get(
                f"{self._base}/asterisk/info", auth=self._auth, timeout=10
            ) as resp:
                if resp.status == 401:
                    raise AriAuthError
                resp.raise_for_status()
                return await resp.json()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise AriConnectionError(str(err)) from err

    # ---- ciclo di vita ----

    def start(self) -> None:
        """Avvia l'ascolto degli eventi."""
        self._ws_task = self._hass.async_create_background_task(
            self._run(), "spamcheck_ari_listener"
        )

    async def async_close(self) -> None:
        """Ferma l'ascolto e i timer pendenti."""
        if self._ws_task:
            self._ws_task.cancel()
        for task in list(self._tasks):
            task.cancel()
        for fut in self._waiters.values():
            fut.cancel()
        self._waiters.clear()

    async def _run(self) -> None:
        """Riconnessione con backoff esponenziale."""
        backoff = 5
        while True:
            try:
                async with self._session.ws_connect(
                    self._ws_url, auth=self._auth, heartbeat=30
                ) as ws:
                    _LOGGER.info("SpamCheck: connesso ad ARI")
                    backoff = 5
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            await self._handle(json.loads(msg.data))
                        elif msg.type in (
                            aiohttp.WSMsgType.CLOSED,
                            aiohttp.WSMsgType.ERROR,
                        ):
                            break
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("SpamCheck: connessione ARI persa: %s", err)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 300)

    # ---- eventi ----

    async def _handle(self, event: dict[str, Any]) -> None:
        kind = event.get("type")

        if kind == "PlaybackFinished":
            playback_id = event.get("playback", {}).get("id")
            if playback_id:
                self._resolve(f"pb:{playback_id}")
            return

        if kind == "RecordingFinished":
            name = event.get("recording", {}).get("name")
            if name:
                self._resolve(f"rec:{name}")
            return

        channel = event.get("channel", {})
        channel_id = channel.get("id")
        if not channel_id:
            return

        if kind == "StasisStart":
            self._active.add(channel_id)
            caller = channel.get("caller", {})
            args = event.get("args", [])
            payload = {
                "channel_id": channel_id,
                "caller_number": caller.get("number", ""),
                "caller_name": caller.get("name", ""),
                "forwarded": "forwarded" in args,
            }
            self._tasks.add(
                asyncio.create_task(self._timeout(channel_id, DEFAULT_TIMEOUT))
            )
            await self._on_call(payload)

        elif kind in ("StasisEnd", "ChannelDestroyed"):
            self._active.discard(channel_id)

    def _resolve(self, key: str) -> None:
        fut = self._waiters.pop(key, None)
        if fut and not fut.done():
            fut.set_result(True)

    async def _timeout(self, channel_id: str, seconds: int) -> None:
        """Chiude la chiamata se nessuna automazione l'ha gestita."""
        try:
            await asyncio.sleep(seconds)
            if channel_id in self._active:
                _LOGGER.info("SpamCheck: timeout, chiudo il canale %s", channel_id)
                await self.hangup(channel_id)
        except asyncio.CancelledError:
            pass
        except (AriError, aiohttp.ClientError, asyncio.TimeoutError) as err:
            # Il canale potrebbe essere già chiuso da Asterisk
            _LOGGER.debug("SpamCheck: impossibile chiudere %s: %s", channel_id, err)
        finally:
            self._tasks.discard(asyncio.current_task())

    # ---- comandi sui canali ----

    async def _post(self, path: str, **params: str) -> None:
        async with self._session.post(
            f"{self._base}{path}", auth=self._auth, params=params or None, timeout=10
        ) as resp:
            resp.raise_for_status()

    async def answer(self, channel_id: str) -> None:
        await self._post(f"/channels/{channel_id}/answer")

    async def play(self, channel_id: str, media: str) -> None:
        await self._post(f"/channels/{channel_id}/play", media=media)

    async def play_and_wait(self, channel_id: str, media: str) -> None:
        """Riproduce un media e attende la fine della riproduzione."""
        playback_id = uuid.uuid4().hex
        key = f"pb:{playback_id}"
        fut = asyncio.get_running_loop().create_future()
        self._waiters[key] = fut
        try:
            await self._post(f"/channels/{channel_id}/play/{playback_id}", media=media)
            await asyncio.wait_for(fut, WAIT_TIMEOUT)
        finally:
            self._waiters.pop(key, None)

    async def record_and_wait(
        self, channel_id: str, name: str, silence_seconds: int, max_seconds: int = 30
    ) -> None:
        """Registra il chiamante finché non c'è silenzio di N secondi (o si raggiunge il massimo)."""
        key = f"rec:{name}"
        fut = asyncio.get_running_loop().create_future()
        self._waiters[key] = fut
        try:
            await self._post(
                f"/channels/{channel_id}/record",
                name=name,
                format="sln16",
                maxSilenceSeconds=str(silence_seconds),
                maxDurationSeconds=str(max_seconds),
                beep="false",
                ifExists="overwrite",
            )
            await asyncio.wait_for(fut, max_seconds + WAIT_TIMEOUT)
        finally:
            self._waiters.pop(key, None)

    async def fetch_recording(self, name: str) -> bytes:
        """Scarica la registrazione (PCM 16 kHz) e la cancella da Asterisk."""
        async with self._session.get(
            f"{self._base}/recordings/stored/{name}/file", auth=self._auth, timeout=30
        ) as resp:
            resp.raise_for_status()
            data = await resp.read()
        try:
            async with self._session.delete(
                f"{self._base}/recordings/stored/{name}", auth=self._auth, timeout=10
            ) as resp:
                resp.raise_for_status()
        except aiohttp.ClientError as err:
            _LOGGER.debug("SpamCheck: impossibile cancellare la registrazione %s: %s", name, err)
        return data

    async def hangup(self, channel_id: str) -> None:
        async with self._session.delete(
            f"{self._base}/channels/{channel_id}", auth=self._auth, timeout=10
        ) as resp:
            resp.raise_for_status()
        self._active.discard(channel_id)
