"""Client minimale per i servizi Wyoming (Piper TTS, Whisper STT) e conversione audio con ffmpeg."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

WYOMING_TIMEOUT = 60
CHUNK_SIZE = 8192


async def _read_event(reader: asyncio.StreamReader) -> tuple[str, dict[str, Any], bytes] | None:
    line = await reader.readline()
    if not line:
        return None
    header = json.loads(line)
    data_len = header.get("data_length", 0)
    data = header.get("data")
    if data is None:
        data = json.loads(await reader.readexactly(data_len)) if data_len else {}
    payload_len = header.get("payload_length", 0)
    payload = await reader.readexactly(payload_len) if payload_len else b""
    return header["type"], data, payload


async def _write_event(
    writer: asyncio.StreamWriter,
    event_type: str,
    data: dict[str, Any] | None = None,
    payload: bytes = b"",
) -> None:
    header: dict[str, Any] = {"type": event_type}
    if data is not None:
        header["data"] = data
    if payload:
        header["payload_length"] = len(payload)
    writer.write(json.dumps(header).encode() + b"\n")
    if payload:
        writer.write(payload)
    await writer.drain()


async def _close(writer: asyncio.StreamWriter) -> None:
    writer.close()
    try:
        await writer.wait_closed()
    except OSError:
        pass


async def tts_pcm(host: str, port: int, text: str, voice: str = "") -> tuple[bytes, int]:
    """Sintetizza il testo con Piper. Restituisce (PCM 16 bit mono, sample rate)."""

    async def _run() -> tuple[bytes, int]:
        reader, writer = await asyncio.open_connection(host, port)
        try:
            data: dict[str, Any] = {"text": text}
            if voice:
                data["voice"] = {"name": voice}
            await _write_event(writer, "synthesize", data)
            rate = 22050
            chunks: list[bytes] = []
            while True:
                event = await _read_event(reader)
                if event is None:
                    break
                etype, edata, payload = event
                if etype == "audio-start":
                    rate = edata.get("rate", rate)
                elif etype == "audio-chunk":
                    chunks.append(payload)
                elif etype == "audio-stop":
                    break
            return b"".join(chunks), rate
        finally:
            await _close(writer)

    return await asyncio.wait_for(_run(), WYOMING_TIMEOUT)


async def tts_stream(
    host: str,
    port: int,
    text: str,
    voice: str,
    sink: Callable[[bytes], Awaitable[None]],
) -> int:
    """Sintetizza con Piper e manda l'audio a 8 kHz a `sink` mentre arriva.

    Restituisce i byte prodotti a 8 kHz (PCM 16 bit mono, formato AudioSocket).
    """
    reader, writer = await asyncio.open_connection(host, port)
    proc: asyncio.subprocess.Process | None = None
    total = 0
    try:
        data: dict[str, Any] = {"text": text}
        if voice:
            data["voice"] = {"name": voice}
        await _write_event(writer, "synthesize", data)
        event = await asyncio.wait_for(_read_event(reader), WYOMING_TIMEOUT)
        if event is None or event[0] != "audio-start":
            raise RuntimeError("Piper non ha avviato l'audio")
        rate = int(event[1].get("rate", 22050))
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "s16le",
            "-ar",
            str(rate),
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-ar",
            "8000",
            "-ac",
            "1",
            "-f",
            "s16le",
            "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert proc.stdin is not None and proc.stdout is not None
        stdin = proc.stdin
        stdout = proc.stdout

        async def feed() -> None:
            while True:
                event = await asyncio.wait_for(_read_event(reader), WYOMING_TIMEOUT)
                if event is None or event[0] == "audio-stop":
                    break
                if event[0] == "audio-chunk":
                    stdin.write(event[2])
                    await stdin.drain()
            stdin.close()

        async def pump() -> None:
            nonlocal total
            while True:
                chunk = await stdout.read(4096)
                if not chunk:
                    break
                total += len(chunk)
                await sink(chunk)

        await asyncio.gather(feed(), pump())
        await proc.wait()
        if proc.returncode != 0:
            err = await proc.stderr.read() if proc.stderr else b""
            raise RuntimeError(f"ffmpeg: {err.decode(errors='replace').strip()}")
        return total
    finally:
        if proc is not None and proc.returncode is None:
            proc.kill()
        await _close(writer)


# Scala del volume come quella dei lettori: segue l'orecchio, non l'ampiezza.
# 100 = volume originale, ogni punto in meno toglie 0,5 dB (20 -> -40 dB, appena
# percettibile), 0 = silenzio.
VOLUME_DB_RANGE = 50


def _volume_args(volume: int) -> list[str]:
    """Argomenti ffmpeg per il volume da 0 a 100 (lista vuota a 100)."""
    volume = max(0, min(100, int(volume)))
    if volume >= 100:
        return []
    if volume == 0:
        return ["-af", "volume=0"]
    db = -VOLUME_DB_RANGE * (100 - volume) / 100
    return ["-af", f"volume={db:.1f}dB"]


async def mp3_stream(
    path: str, sink: Callable[[bytes], Awaitable[None]], volume: int = 100
) -> int:
    """Converte un file audio in PCM 8 kHz con ffmpeg e lo manda a `sink` mentre viene prodotto.

    `volume` è da 0 a 100 (100 = volume originale). Restituisce i byte prodotti.
    """
    volume_args = _volume_args(volume)
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-loglevel",
        "error",
        "-i",
        path,
        *volume_args,
        "-ar",
        "8000",
        "-ac",
        "1",
        "-f",
        "s16le",
        "pipe:1",
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    assert proc.stdout is not None
    total = 0
    try:
        while True:
            chunk = await proc.stdout.read(4096)
            if not chunk:
                break
            total += len(chunk)
            await sink(chunk)
        await proc.wait()
        if proc.returncode != 0:
            err = await proc.stderr.read() if proc.stderr else b""
            raise RuntimeError(f"ffmpeg: {err.decode(errors='replace').strip()}")
        return total
    finally:
        if proc.returncode is None:
            proc.kill()


async def stt_text(host: str, port: int, pcm16k: bytes, language: str) -> str:
    """Trascrive PCM 16 bit mono a 16 kHz con Whisper. Restituisce il testo."""

    async def _run() -> str:
        reader, writer = await asyncio.open_connection(host, port)
        try:
            fmt = {"rate": 16000, "width": 2, "channels": 1}
            await _write_event(writer, "transcribe", {"language": language})
            await _write_event(writer, "audio-start", fmt)
            for i in range(0, len(pcm16k), CHUNK_SIZE):
                await _write_event(writer, "audio-chunk", fmt, pcm16k[i : i + CHUNK_SIZE])
            await _write_event(writer, "audio-stop", {})
            while True:
                event = await _read_event(reader)
                if event is None:
                    return ""
                etype, edata, _ = event
                if etype == "transcript":
                    return edata.get("text", "")
        finally:
            await _close(writer)

    return await asyncio.wait_for(_run(), WYOMING_TIMEOUT)


AUDIO_FMT_16K = {"rate": 16000, "width": 2, "channels": 1}


class SttStream:
    """Trascrizione in streaming con Whisper: l'audio viene inviato mentre arriva."""

    def __init__(self, host: str, port: int, language: str) -> None:
        self._host = host
        self._port = port
        self._language = language
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self.chunks = 0
        self.sent_bytes = 0

    async def start(self) -> None:
        self._reader, self._writer = await asyncio.open_connection(self._host, self._port)
        await _write_event(self._writer, "transcribe", {"language": self._language})
        await _write_event(self._writer, "audio-start", AUDIO_FMT_16K)

    async def send(self, pcm16k: bytes) -> None:
        if self._writer is None:
            raise RuntimeError("stream STT non avviato")
        await _write_event(self._writer, "audio-chunk", AUDIO_FMT_16K, pcm16k)
        self.chunks += 1
        self.sent_bytes += len(pcm16k)

    async def finish(self) -> str:
        """Chiude l'audio e restituisce la trascrizione."""
        if self._writer is None or self._reader is None:
            return ""
        try:
            await _write_event(self._writer, "audio-stop", {})
            while True:
                event = await asyncio.wait_for(_read_event(self._reader), WYOMING_TIMEOUT)
                if event is None:
                    return ""
                etype, edata, _ = event
                if etype == "transcript":
                    return edata.get("text", "")
        finally:
            await self.close()

    async def close(self) -> None:
        if self._writer is not None:
            await _close(self._writer)
            self._writer = None


async def _ffmpeg(args: list[str], stdin: bytes = b"") -> bytes:
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-loglevel",
        "error",
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate(stdin)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg: {err.decode(errors='replace').strip()}")
    return out


async def pcm_to_wav_8k(pcm: bytes, rate: int) -> bytes:
    """PCM 16 bit mono -> WAV 8 kHz, formato usato da Asterisk."""
    return await _ffmpeg(
        ["-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0", "-ar", "8000", "-ac", "1", "-f", "wav", "pipe:1"],
        pcm,
    )


async def mp3_to_wav_8k(path: str, volume: int = 100) -> bytes:
    """File mp3 -> WAV 8 kHz, formato usato da Asterisk. `volume` da 0 a 100."""
    volume_args = _volume_args(volume)
    return await _ffmpeg(
        ["-i", path, *volume_args, "-ar", "8000", "-ac", "1", "-f", "wav", "pipe:1"]
    )


async def pcm_to_slin8k(pcm: bytes, rate: int) -> bytes:
    """PCM 16 bit mono -> PCM 16 bit mono a 8 kHz (formato AudioSocket)."""
    return await _ffmpeg(
        ["-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0", "-ar", "8000", "-ac", "1", "-f", "s16le", "pipe:1"],
        pcm,
    )


async def mp3_to_slin8k(path: str) -> bytes:
    """File audio -> PCM 16 bit mono a 8 kHz (formato AudioSocket)."""
    return await _ffmpeg(["-i", path, "-ar", "8000", "-ac", "1", "-f", "s16le", "pipe:1"])


async def describe(host: str, port: int) -> dict[str, Any]:
    """Chiede al servizio Wyoming la sua descrizione (voci, modelli). Serve anche come test di raggiungibilità."""

    async def _run() -> dict[str, Any]:
        reader, writer = await asyncio.open_connection(host, port)
        try:
            await _write_event(writer, "describe")
            while True:
                event = await _read_event(reader)
                if event is None:
                    raise RuntimeError("nessuna risposta dal servizio")
                etype, edata, _ = event
                if etype == "info":
                    return edata
        finally:
            await _close(writer)

    return await asyncio.wait_for(_run(), 10)


def piper_voice_names(info: dict[str, Any], lang: str = "it") -> list[str]:
    """Nomi delle voci Piper, prima quelle nella lingua indicata, altrimenti tutte."""
    italian: list[str] = []
    everything: list[str] = []
    for program in info.get("tts", []):
        for voice in program.get("voices", []):
            name = voice.get("name")
            if not name:
                continue
            everything.append(name)
            if any(str(code).lower().startswith(lang) for code in voice.get("languages", [])):
                italian.append(name)
    return sorted(set(italian or everything))
