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


async def play_pcm(writer: asyncio.StreamWriter, pcm8k: bytes) -> None:
    """Invia audio PCM 8 kHz al chiamante a velocità reale (un frame ogni 20 ms)."""
    for offset in range(0, len(pcm8k), FRAME_BYTES):
        await send_message(writer, KIND_AUDIO, pcm8k[offset : offset + FRAME_BYTES])
        await asyncio.sleep(0.02)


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
