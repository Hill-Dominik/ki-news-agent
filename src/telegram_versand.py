"""
telegram_versand.py - Gemeinsamer Telegram-Versand mit Wiederholung (Retry).

Seit 28.11.2026: Ein kurzer DNS-/Netz-Aussetzer liess den Podcast-Versand
sofort scheitern. Jetzt gibt es bis zu 3 Versuche (Pausen 30 s, dann 90 s),
aber nur bei voruebergehenden Fehlern:
  - Verbindungsfehler (ConnectionError) und Zeitueberschreitung (Timeout)
  - HTTP 5xx (Telegram-Server-Problem)
  - HTTP 429 (zu viele Anfragen; Telegrams "retry_after" wird beachtet)
Andere 4xx (z. B. falscher Token, falsche Chat-ID) scheitern sofort.
Der Token taucht in keiner Ausgabe auf.
"""

import os
import time

import requests

PAUSEN = (30, 90)  # Wartezeit vor Versuch 2 und 3 (Sekunden)
MAX_RETRY_AFTER = 300  # laenger als 5 min warten wir bei 429 nicht


def _retry_after(response) -> int | None:
    try:
        return int(response.json().get("parameters", {}).get("retry_after"))
    except Exception:
        return None


def telegram_post(methode: str, timeout: int, **kwargs) -> requests.Response:
    """POST an https://api.telegram.org/bot<TOKEN>/<methode> mit Retry."""
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = f"https://api.telegram.org/bot{token}/{methode}"
    versuche = len(PAUSEN) + 1
    for nr in range(1, versuche + 1):
        grund, pause = None, None
        try:
            response = requests.post(url, timeout=timeout, **kwargs)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            grund = type(e).__name__  # bewusst ohne Text: der enthaelt die URL mit Token
            if nr == versuche:
                raise type(e)(f"Telegram {methode}: {grund} nach {versuche} Versuchen") from None
        else:
            code = response.status_code
            if code < 400:
                if nr > 1:
                    print(f"Telegram {methode}: Versuch {nr} erfolgreich.")
                return response
            if code == 429 or code >= 500:
                grund = f"HTTP {code}"
                if code == 429:
                    ra = _retry_after(response)
                    if ra is not None:
                        pause = min(ra + 1, MAX_RETRY_AFTER)
                if nr == versuche:
                    raise requests.exceptions.HTTPError(
                        f"Telegram {methode}: {grund} nach {versuche} Versuchen", response=response)
            else:
                beschreibung = ""
                try:
                    beschreibung = str(response.json().get("description", ""))[:200]
                except Exception:
                    pass
                raise requests.exceptions.HTTPError(
                    f"Telegram {methode}: HTTP {code} {beschreibung}".strip(), response=response)
        pause = pause if pause is not None else PAUSEN[nr - 1]
        print(f"Telegram {methode}: Versuch {nr}/{versuche} fehlgeschlagen ({grund}), "
              f"neuer Versuch in {pause} s.")
        time.sleep(pause)
