"""Ricezione dell'audio RTP G.711 A-law inviato da Asterisk (ARI externalMedia).

Asterisk invia a Home Assistant i pacchetti RTP con la voce del chiamante. Qui
si decodificano (A-law -> PCM 16 bit), si portano a 16 kHz per Whisper e si
misura l'energia per capire quando la persona ha smesso di parlare.
"""

from __future__ import annotations

import asyncio
import math
import struct

PT_PCMA = 8  # payload type G.711 A-law
SPEECH_RMS = 500  # sopra questa energia (PCM 16 bit) il frame è considerato voce


def _alaw_decode_byte(value: int) -> int:
    """Decodifica un campione A-law in PCM lineare a 16 bit (algoritmo G.711)."""
    value ^= 0x55
    t = (value & 0x0F) << 4
    seg = (value & 0x70) >> 4
    if seg == 0:
        t += 8
    elif seg == 1:
        t += 0x108
    else:
        t += 0x108
        t <<= seg - 1
    return t if value & 0x80 else -t


ALAW_TABLE: list[int] = [_alaw_decode_byte(b) for b in range(256)]


def alaw_to_pcm8k(payload: bytes) -> list[int]:
    """Campioni PCM 16 bit a 8 kHz da un payload A-law."""
    return [ALAW_TABLE[b] for b in payload]


class Upsampler2x:
    """Porta 8 kHz a 16 kHz con interpolazione lineare, mantenendo lo stato tra i frame."""

    def __init__(self) -> None:
        self._last = 0

    def process(self, samples: list[int]) -> list[int]:
        out: list[int] = []
        for sample in samples:
            out.append((self._last + sample) >> 1)
            out.append(sample)
            self._last = sample
        return out


def rtp_payload(packet: bytes) -> bytes | None:
    """Estrae il payload A-law da un pacchetto RTP. None se non è A-law o non è valido."""
    if len(packet) < 12 or (packet[0] >> 6) != 2:
        return None
    if packet[1] & 0x7F != PT_PCMA:
        return None
    offset = 12 + 4 * (packet[0] & 0x0F)  # header + CSRC
    if packet[0] & 0x10:  # estensione header
        if len(packet) < offset + 4:
            return None
        ext_len = struct.unpack(">H", packet[offset + 2 : offset + 4])[0]
        offset += 4 + 4 * ext_len
    return packet[offset:]


def pcm_rms(pcm: bytes) -> float:
    """Energia media (RMS) di un blocco PCM 16 bit."""
    count = len(pcm) // 2
    if count == 0:
        return 0.0
    samples = struct.unpack(f"<{count}h", pcm[: count * 2])
    return math.sqrt(sum(s * s for s in samples) / count)


class RtpListener(asyncio.DatagramProtocol):
    """Riceve RTP da Asterisk e mette in coda blocchi PCM 16 kHz (640 byte = 20 ms)."""

    def __init__(self) -> None:
        self.frames: asyncio.Queue[bytes] = asyncio.Queue()
        self.packets = 0  # pacchetti UDP ricevuti, anche se non validi
        self._upsampler = Upsampler2x()

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.packets += 1
        payload = rtp_payload(data)
        if not payload:
            return
        samples = self._upsampler.process(alaw_to_pcm8k(payload))
        self.frames.put_nowait(struct.pack(f"<{len(samples)}h", *samples))


async def open_listener() -> tuple[asyncio.DatagramTransport, RtpListener, int]:
    """Apre una porta UDP libera. Restituisce (transport, protocollo, porta)."""
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.create_datagram_endpoint(
        RtpListener, local_addr=("0.0.0.0", 0)
    )
    port = transport.get_extra_info("sockname")[1]
    return transport, protocol, port
