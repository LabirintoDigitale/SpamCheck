"""Protocollo AudioSocket di Asterisk (senza dipendenze da Home Assistant).

Formato dei messaggi (Asterisk 20.6.0, res/res_audiosocket.c):
- 0x01 + lunghezza 0x0010 (big-endian) + UUID della chiamata (16 byte), all'inizio.
- 0x10 + lunghezza (2 byte, big-endian) + PCM lineare 16 bit a 8 kHz, per l'audio.
- 0x00 + lunghezza 0x0000: chiude la sessione.
"""

from __future__ import annotations

import asyncio
import struct

KIND_HANGUP = 0x00
KIND_UUID = 0x01
KIND_AUDIO = 0x10
FRAME_BYTES = 320  # 20 ms di PCM 8 kHz, 16 bit


async def read_message(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    """Legge un messaggio: (tipo, payload)."""
    header = await reader.readexactly(3)
    kind = header[0]
    (length,) = struct.unpack(">H", header[1:3])
    payload = await reader.readexactly(length) if length else b""
    return kind, payload


async def send_message(writer: asyncio.StreamWriter, kind: int, payload: bytes = b"") -> None:
    """Invia un messaggio con tipo e lunghezza."""
    writer.write(bytes([kind]) + struct.pack(">H", len(payload)) + payload)
    await writer.drain()


SILENCE_FRAME = bytes(FRAME_BYTES)
FRAME_INTERVAL = 0.02  # secondi


async def sender(
    writer: asyncio.StreamWriter,
    out_queue: asyncio.Queue[bytes],
    ended: asyncio.Event,
) -> None:
    """Invia audio ad Asterisk a intervalli regolari per tutta la chiamata.

    Asterisk chiude la sessione se non riceve dati per 2 secondi: quindi, quando
    non c'è niente da dire, manda silenzio. Le frasi arrivano dalla coda.
    """
    loop = asyncio.get_running_loop()
    next_time = loop.time()
    try:
        while not ended.is_set():
            try:
                frame = out_queue.get_nowait()
            except asyncio.QueueEmpty:
                frame = SILENCE_FRAME
            await send_message(writer, KIND_AUDIO, frame)
            next_time += FRAME_INTERVAL
            await asyncio.sleep(max(0.0, next_time - loop.time()))
    except (ConnectionError, OSError):
        ended.set()


async def play_pcm(out_queue: asyncio.Queue[bytes], pcm8k: bytes) -> None:
    """Mette in coda l'audio da riprodurre (un frame da 20 ms per elemento) e attende la fine."""
    loop = asyncio.get_running_loop()
    for offset in range(0, len(pcm8k), FRAME_BYTES):
        out_queue.put_nowait(pcm8k[offset : offset + FRAME_BYTES])
    # PCM 8 kHz 16 bit: 16000 byte al secondo. Limite di sicurezza se la chiamata cade.
    deadline = loop.time() + len(pcm8k) / 16000 + 1
    while not out_queue.empty() and loop.time() < deadline:
        await asyncio.sleep(FRAME_INTERVAL)


async def pump_audio(
    reader: asyncio.StreamReader, queue: asyncio.Queue[bytes], ended: asyncio.Event
) -> None:
    """Legge continuamente l'audio del chiamante e lo mette in coda.

    Imposta `ended` quando la chiamata finisce (connessione chiusa o messaggio di chiusura).
    """
    try:
        while True:
            kind, payload = await read_message(reader)
            if kind == KIND_HANGUP:
                break
            if kind == KIND_AUDIO and payload:
                queue.put_nowait(payload)
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        ended.set()
