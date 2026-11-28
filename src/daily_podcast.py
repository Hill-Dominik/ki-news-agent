"""
daily_podcast.py - Erzeugt einmal taeglich einen kurzen Podcast (Audio) aus
den News-Eintraegen der letzten 24 Stunden und verschickt ihn per Telegram.

Laeuft in einem eigenen, komplett unabhaengigen Workflow (daily-podcast.yml),
kurz nach dem taeglichen Sammellauf - ruehrt weder diesen noch die anderen
Workflows (weekly-summary, weekly-telegram-send) an.
"""

import json
import os
import re
import sys
from datetime import date, datetime

from dotenv import load_dotenv
load_dotenv()

import anthropic
from google.cloud import texttospeech
from google.oauth2 import service_account

from db import get_client
from utils import hole_eintraege, gruppiere_nach_kategorie, formatiere_fuer_prompt
from telegram_versand import telegram_post

# Ablage der zuletzt erzeugten MP3 (nur wo /data existiert, also im Container auf dienste).
# Damit kann man nach einem Versandfehler nachsenden, ohne neu zu erzeugen:
#   python src/daily_podcast.py --nachsenden
ABLAGE = os.environ.get("PODCAST_ABLAGE", "/data/podcast_letzter.mp3")

MODELL = "claude-haiku-4-5-20251001"  # seit 23.11.2026 statt Sonnet (Kostensenkung)
STIMME = "de-DE-Neural2-B"  # maennliche Stimme; de-DE-Neural2-A waere weiblich

SYSTEM_PROMPT = """Du schreibst das Skript fuer einen kurzen taeglichen \
KI-News-Podcast auf Deutsch, zum Vorlesen per Text-zu-Sprache.

Du bekommst eine Liste von News-Eintraegen des heutigen Tages, gruppiert \
nach Kategorie.

WICHTIG - reiner Sprechtext, kein Markdown:
- Keine Ueberschriften (kein #), keine Bullet-Points (kein -), keine \
Sternchen oder sonstige Formatierung - alles wuerde beim Vorlesen woertlich \
mitgesprochen werden
- Ein zusammenhaengender, natuerlich klingender Fliesstext mit Uebergaengen \
zwischen den Themen (z.B. "Weiter geht's mit...", "Ausserdem gab es heute...")
- Kurze Begruessung am Anfang ("Hier ist dein KI-News-Update fuer den {datum}."), \
kein Abmoderations-Kitsch am Ende noetig, ein kurzer Abschluss reicht

Laenge: an der Menge der Themen orientieren, tendenziell kompakt (ca. 3-6 \
Minuten Sprechzeit, das sind grob 500-900 Woerter). Bei wenigen Eintraegen \
lieber kurz halten statt kuenstlich strecken.

Antworte NUR mit dem reinen Sprechtext, sonst nichts."""


def generiere_sprechtext(rohdaten: str) -> str:
    heute = date.today().strftime("%d.%m.%Y")
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    response = client.messages.create(
        model=MODELL,
        max_tokens=4096,
        system=SYSTEM_PROMPT.replace("{datum}", heute),
        messages=[{"role": "user", "content": rohdaten}],
    )
    # Nur Text-Bloecke rausfiltern - Sonnet kann zusaetzlich ThinkingBlocks
    # zurueckgeben, die keinen .text haben.
    text_bloecke = [b.text for b in response.content if b.type == "text"]
    return "\n".join(text_bloecke).strip()


def chunke_text(text: str, max_chars: int = 4500) -> list[str]:
    """
    Teilt Text in Stuecke unter max_chars auf (Google-Limit: 5000 Zeichen
    pro Anfrage, 4500 als Sicherheitspuffer), getrennt an Satzenden statt
    mitten im Wort. Im Normalfall (3-6 Min. Podcast) reicht ein einziges
    Stueck - das ist nur ein Sicherheitsnetz fuer besonders newsreiche Tage.
    """
    saetze = text.split(". ")
    chunks = []
    aktuell = ""
    for satz in saetze:
        satz = satz.strip()
        if not satz:
            continue
        kandidat = f"{aktuell} {satz}.".strip() if aktuell else f"{satz}."
        if len(kandidat) > max_chars and aktuell:
            chunks.append(aktuell)
            aktuell = f"{satz}."
        else:
            aktuell = kandidat
    if aktuell:
        chunks.append(aktuell)
    return chunks


def escape_xml(text: str) -> str:
    """Escaped XML-Sonderzeichen, damit der Text in SSML eingebettet werden kann."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def baue_ssml(text: str) -> str:
    """
    Wandelt einen Text-Chunk in gueltiges SSML um. "KI" und "IT" werden
    (seit 23.11.2026 auch "AI")
    ueber <say-as interpret-as="characters"> buchstabiert ausgesprochen -
    der von Google vorgesehene Mechanismus dafuer. Klingt natuerlicher als
    Punkte im Text ("K.I."), die zu unnatuerlich langen Pausen und
    teils falscher Aussprache fuehren koennen.
    """
    text = escape_xml(text)
    text = re.sub(r"\bKI\b", '<say-as interpret-as="characters">KI</say-as>', text)
    text = re.sub(r"\bIT\b", '<say-as interpret-as="characters">IT</say-as>', text)
    text = re.sub(r"\bAI\b", '<say-as interpret-as="characters">AI</say-as>', text)
    return f"<speak>{text}</speak>"


def erzeuge_audio(text: str) -> bytes:
    credentials_info = json.loads(os.environ["GOOGLE_TTS_CREDENTIALS"])
    credentials = service_account.Credentials.from_service_account_info(credentials_info)
    client = texttospeech.TextToSpeechClient(credentials=credentials)

    voice = texttospeech.VoiceSelectionParams(language_code="de-DE", name=STIMME)
    audio_config = texttospeech.AudioConfig(audio_encoding=texttospeech.AudioEncoding.MP3)

    audio_teile = []
    for chunk in chunke_text(text, max_chars=4000):  # etwas Puffer fuer SSML-Tags
        synthesis_input = texttospeech.SynthesisInput(ssml=baue_ssml(chunk))
        response = client.synthesize_speech(
            input=synthesis_input, voice=voice, audio_config=audio_config
        )
        audio_teile.append(response.audio_content)

    return b"".join(audio_teile)  # einfaches Aneinanderhaengen der MP3-Teile


def sende_telegram_audio(audio_bytes: bytes, titel: str, chat_id: str | None = None) -> None:
    chat_id = chat_id or os.environ["TELEGRAM_CHAT_ID"]
    telegram_post(
        "sendAudio",
        timeout=60,
        data={"chat_id": chat_id, "title": titel},
        files={"audio": ("podcast.mp3", audio_bytes, "audio/mpeg")},
    )


def speichere_ablage(audio_bytes: bytes) -> None:
    """MP3 vor dem Versand ablegen. Fehler hier stoppen den Versand nicht."""
    ordner = os.path.dirname(ABLAGE)
    if not ordner or not os.path.isdir(ordner):
        return  # z. B. GitHub Actions: kein /data
    try:
        tmp = ABLAGE + ".tmp"
        with open(tmp, "wb") as f:
            f.write(audio_bytes)
        os.replace(tmp, ABLAGE)
        print(f"MP3 abgelegt: {ABLAGE}")
    except OSError as e:
        print(f"MP3 nicht abgelegt ({type(e).__name__}), Versand laeuft trotzdem.")


def nachsenden() -> None:
    """Zuletzt abgelegte MP3 erneut an den Kanal schicken (ohne Neu-Erzeugen)."""
    if not os.path.exists(ABLAGE):
        print(f"Keine Ablage gefunden: {ABLAGE}")
        sys.exit(2)
    with open(ABLAGE, "rb") as f:
        audio_bytes = f.read()
    tag = datetime.fromtimestamp(os.path.getmtime(ABLAGE)).strftime("%d.%m.%Y")
    sende_telegram_audio(audio_bytes, titel=f"KI-News-Podcast {tag}")
    print(f"Podcast vom {tag} nachgesendet ({len(audio_bytes) / 1024:.0f} KB).")


def lies_test_chat_id() -> str | None:
    """
    Private Chat-ID fuer Testversand. Wird beim manuellen Start als
    workflow_dispatch-Input uebergeben und hier direkt aus der Event-Datei
    gelesen - so taucht sie weder im Code noch im oeffentlichen Log auf.
    """
    pfad = os.environ.get("GITHUB_EVENT_PATH")
    if not pfad or not os.path.exists(pfad):
        return None
    with open(pfad, encoding="utf-8") as f:
        event = json.load(f)
    wert = str((event.get("inputs") or {}).get("test_chat_id") or "").strip()
    return wert or None


def main():
    client = get_client()

    eintraege = hole_eintraege(client, tage=1, relevanz_filter=["Hoch", "Mittel"])
    print(f"{len(eintraege)} Eintraege (Hoch+Mittel) der letzten 24h gefunden.")

    if not eintraege:
        print("Keine Eintraege, kein Podcast generiert.")
        return

    gruppen = gruppiere_nach_kategorie(eintraege)
    rohdaten = formatiere_fuer_prompt(gruppen)

    sprechtext = generiere_sprechtext(rohdaten)
    print(f"Sprechtext generiert ({len(sprechtext)} Zeichen).")

    audio_bytes = erzeuge_audio(sprechtext)
    print(f"Audio erzeugt ({len(audio_bytes) / 1024:.0f} KB).")

    if os.environ.get("TEST_MODUS", "").lower() == "true":
        # Testlauf: NICHT in den oeffentlichen Kanal senden, sondern MP3 +
        # Sprechtext als Datei ablegen (Workflow laedt sie als Artifact hoch).
        with open("podcast_test.mp3", "wb") as f:
            f.write(audio_bytes)
        with open("podcast_test.txt", "w", encoding="utf-8") as f:
            f.write(sprechtext)
        test_chat = lies_test_chat_id()
        if test_chat:
            heute = date.today().strftime("%d.%m.%Y")
            sende_telegram_audio(audio_bytes, titel=f"TEST KI-News-Podcast {heute}", chat_id=test_chat)
            print("TEST_MODUS: Podcast privat an Test-Chat geschickt (nicht an den Kanal).")
        else:
            print("TEST_MODUS: Podcast NICHT verschickt, als Datei gespeichert.")
        return

    speichere_ablage(audio_bytes)
    heute = date.today().strftime("%d.%m.%Y")
    sende_telegram_audio(audio_bytes, titel=f"KI-News-Podcast {heute}")

    print("Podcast per Telegram verschickt.")


if __name__ == "__main__":
    if "--nachsenden" in sys.argv[1:]:
        nachsenden()
    else:
        main()
