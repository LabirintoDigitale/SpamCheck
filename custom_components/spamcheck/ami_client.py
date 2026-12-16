"""Client AMI minimale: fa login, invia un Originate verso il contesto dei messaggi e chiude.

Il SIP MESSAGE parte dal dialplan (contesto spamcheck-msg, applicazione MessageSend):
qui serve solo avviare la chiamata locale con le variabili giuste.
"""

from __future__ import annotations

import asyncio
import base64

MSG_CONTEXT = "spamcheck-msg"
TIMEOUT = 10


class AmiError(Exception):
    """Errore restituito da Asterisk o dalla connessione AMI."""


async def _read_response(reader: asyncio.StreamReader) -> dict[str, str]:
    """Legge una risposta AMI completa (righe Chiave: valore fino a una riga vuota)."""
    headers: dict[str, str] = {}
    while True:
        raw = await asyncio.wait_for(reader.readline(), timeout=TIMEOUT)
        if not raw:
            raise AmiError("connessione AMI chiusa")
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            if headers:
                return headers
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip()] = value.strip()


def _action(name: str, fields: list[tuple[str, str]]) -> bytes:
    lines = [f"Action: {name}"] + [f"{k}: {v}" for k, v in fields]
    return ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")


async def send_message_via_dialplan(
    host: str,
    port: int,
    username: str,
    secret: str,
    target: str,
    body: str,
    from_uri: str = "sip:spamcheck@localhost",
) -> None:
    """Avvia il contesto spamcheck-msg che invia `body` a `target` (es. "sip:81621b")."""
    writer: asyncio.StreamWriter | None = None
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), TIMEOUT)
        await asyncio.wait_for(reader.readline(), TIMEOUT)  # banner "Asterisk Call Manager/..."

        writer.write(_action("Login", [("Username", username), ("Secret", secret)]))
        await writer.drain()
        resp = await _read_response(reader)
        if resp.get("Response") != "Success":
            raise AmiError(f"login AMI rifiutato: {resp.get('Message', '?')}")

        # Il testo va in base64: così non ci sono virgole né caratteri che AMI interpreta
        # nel campo Variable. Il dialplan lo decodifica con BASE64_DECODE.
        encoded = base64.b64encode(body.encode("utf-8")).decode("ascii")
        variables: list[tuple[str, str]] = [
            ("Variable", f"MSG_TO={target}"),
            ("Variable", f"MSG_FROM={from_uri}"),
            ("Variable", f"MSG_B64={encoded}"),
        ]
        fields: list[tuple[str, str]] = [
            ("Channel", f"Local/s@{MSG_CONTEXT}"),
            ("Context", MSG_CONTEXT),
            ("Exten", "s"),
            ("Priority", "1"),
            ("Timeout", "10000"),
            ("Async", "true"),
        ] + variables
        writer.write(_action("Originate", fields))
        await writer.drain()
        resp = await _read_response(reader)
        if resp.get("Response") != "Success":
            raise AmiError(f"Originate rifiutato: {resp.get('Message', '?')}")

        writer.write(_action("Logoff", []))
        await writer.drain()
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass


def ami_target(tech: str, resource: str) -> str:
    """Converte (tech, interno) nell'URI usato da MessageSend."""
    return f"pjsip:{resource}" if tech == "PJSIP" else f"sip:{resource}"


