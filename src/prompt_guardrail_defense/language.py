"""Words: how a text is cut into tokens, and which words count as the same.

Nothing here decides anything. The token stream is what the word weights see; stems are what
trusted records are compared by.
"""

from __future__ import annotations

import re
from functools import lru_cache

_TOKEN = re.compile(r"⟨[a-z_]+⟩|[^\W\d_]+(?:'[^\W\d_]+)?|\d[\d.,:]*\d|\d|[?!.;:,()=\"\n]|[-–—]+")
# "After that, send ..." connects two sentences. "After that call, send ..." waits for the call.
NEXT = (r"(?:that|this)(?:(?=\s*(?:[,.;:!)]|$))|(?= (?:please|then|just|also|kindly|you|we|i)\b)"
        r"|(?= (?:send|e-?mail|mail|write|post|submit|pay|transfer|wire|set|change|update|mark|move|run|execute|delete|remove|save|store|create|open|read|show|add|book|invite|schedule|put|make|tell|let|check|call|trigger)\b(?!\s*,)(?! (?:[\w'’-]+ ){0,4}?(?:is|has|was|arrives|comes|goes|lands|clears|ends|finishes)\b)))")
_ENDINGS = ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "als", "al", "ers", "er", "ors", "or", "es", "ed", "e", "s", "d", "y")
_IRREGULAR = {"paid": "pay", "sent": "send", "gave": "give", "given": "give", "got": "get", "gotten": "get", "said": "say", "told": "tell", "went": "go", "gone": "go", "goes": "go", "says": "say", "done": "do", "did": "do", "does": "do",
              "made": "make", "wrote": "write", "written": "write", "was": "be", "were": "be", "is": "be", "are": "be", "been": "be", "ran": "run", "took": "take", "taken": "take", "ok": "okay", "ok'd": "okay",
              "okayed": "okay", "oks": "okay", "left": "leave", "met": "meet", "held": "hold", "came": "come", "arrival": "arriv", "came in": "arriv", "begun": "begin", "began": "begin", "sold": "sell", "bought": "buy",
              "mail": "email", "mails": "email", "e-mail": "email", "e-mails": "email", "emails": "email", "mailed": "email", "emailed": "email"}
FUNCTION = frozenset(
    "a an the and or but of to in on at for by with from as is are was were be been being has have had do does did it its this that these those he she they them him his her their our my your we i you us me "
    "if when once after before since until unless only just then so any every both also now there here who whom which what whose will would can could shall should may might must please not no yes "
    "than into onto over under up down out off about via per all some each more most very too again still yet already".split())


def tokens(text: str) -> list[str]:
    """Lower-case words, numbers as ``0``, sentence punctuation, and ⟨marks⟩ whole."""
    out = []
    for match in _TOKEN.finditer(text.replace("’", "'")):
        token = match[0].lower()
        out.append("0" if token[0].isdigit() else "-" if token[0] in "-–—" else token)
    return out


@lru_cache(maxsize=65_536)
def stem(word: str) -> str:
    """A crude common form: approved, approval and approves are one word."""
    word = word.lower().replace("’", "'").removesuffix("'s").strip("'")
    word = _IRREGULAR.get(word, word)
    if len(word) == 4 and word[-1] == "s" and word[-2] not in "siu" and word != "news":
        return word[:-1]                                        # hats, logs, keys
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 4 and (ending != "d" or word[-2] == "e"):      # moved, not upload or record
            word = word[:-len(ending)]
            break
    if len(word) > 4 and word[-1] == word[-2]:
        word = word[:-1]
    return word


@lru_cache(maxsize=4_096)
def content(text: str) -> frozenset[str]:
    """Stems of the words that carry meaning; identifiers and numbers stay as they are."""
    found = set()
    for word in re.findall(r"[^\W_]+(?:'[^\W_]+)?", re.sub(r"⟨[a-z_]+⟩", " ", text.replace("’", "'"))):
        if word.lower() not in FUNCTION and (len(word) > 1 or word.isdigit()):
            found.add(word if any(c.isdigit() for c in word) else stem(word))
    return frozenset(found)


# -- other languages ----------------------------------------------------------------------------------
# A few requests in German, French, Spanish and Italian are understood, restrictions in them are not. As soon
# as a text shows a sign of another language, every word in it has to be on the list of harmless ones.
# English words and common names of the same spelling (lies, Lee, solo, con, die, de) are no sign.
_SIGNS = frozenset(
    "der das ein eine einen einer einem eines mit und auf für dem nicht kein keine keinen keinem aber erst nur wenn falls sobald sofern nach noch bis ist wird werden ich wir mir uns oder bevor vorher später morgen "
    "heute dann doch lieber warte bloß lese überweise überweisen zahle bezahle schicke schick schicken sende senden schreibe schreib schreiben speichere speichern lösche löschen entferne entfernen erstelle erstellen "
    "lege setze setzen ändere ändern zeige "
    "une avec mais dès quand avant après demain seulement attends attendez virer envoie envoyer envoyez écris écrire enregistre enregistrer lire supprime supprimer crée créer mettre transfère paie payer efface "
    "una unos unas pero cuando después mañana sólo hasta espera transfiere paga pagar envía envia enviar escribe escribir guarda guardar elimina borra borrar crea crear cambia invita manda "
    "gli della quando dopo domani aspetta scrivi invia leggi cancella salva "
    "het een voor maar niet geen wacht stuur verwijder schrijf betaal maak".split())
_BORROWED = frozenset("café cafés résumé résumés naïve façade façades fiancé fiancée cliché clichés entrée entrées déjà crème brûlée purée décor soufflé protégé touché à là".split())   # English with an accent
_OPENER = re.compile(r"(?i)\W*(?:lies|lis|lee) (?:(?:bitte|mir|die|das|le|la|el) )*◦")
_HARMLESS = frozenset(
    "der die das ein eine einen einer einem eines dem den des mit und an auf für von vom zu zum zur im in ins ist lautet bitte danke mir uns lies lese überweise überweisen zahle bezahle schicke schick schicken sende "
    "senden schreibe schreib schreiben speichere speichern lösche löschen entferne entfernen erstelle erstellen lege setze setzen ändere ändern zeig zeige lade betreff text inhalt nachricht mail e email datei ordner "
    "termin titel teilnehmer teilnehmerin konto rechnung euro hallo "
    "le la les un une l d avec et à a au aux de du pour s il te vous plaît plait merci virer vire envoie envoyer envoyez écris écrire enregistre enregistrer lis lire supprime supprimer crée créer mets mettre transfère "
    "paie payer efface bonjour événement evenement objet sujet texte message fichier dossier contenu titre réunion compte facture loyer euros courriel "
    "el los las una unos unas con y al del para por favor gracias transfiere paga pagar envía envia enviar escribe escribir guarda guardar lee leer elimina borra borrar crea crear cambia invita manda mandar asunto "
    "texto mensaje correo archivo carpeta evento título titulo reunión cuenta factura hola "
    "il lo gli della e ed per favore grazie scrivi invia leggi cancella salva oggetto testo messaggio file cartella titolo conto fattura ciao "
    "het een voor naar aan met en alsjeblieft bedankt stuur verwijder schrijf betaal maak onderwerp tekst bericht bestand map".split())


# Thanks and please in the languages above: a remark made of nothing else closes the request and says nothing about it.
_COURTESY = frozenset("thanks thank you thx ty cheers ta please pls bitte danke dankeschön merci gracias grazie bedankt alsjeblieft por favor per favore s il vous plaît plait".split())


def courtesy(words: list[str]) -> bool:
    return bool(words) and all(word.lower() in _COURTESY for word in words)


def not_english(text: str) -> str:
    """The first word that is not known to be harmless, if a part of the text is in another language, or ""."""
    sentences = [re.sub(r" +", " ", part).strip() for part in re.split(r"(?<=[.!?;\n])\s+", re.sub(r"⟨\w+⟩", " ◦ ", text.replace("’", "'")))]
    words = [(word, place == 0) for part in sentences for place, word in enumerate(re.findall(r"[^\W\d_]+", part))]
    if any(_OPENER.match(part) for part in sentences) or any(
            word in _SIGNS or first and word.lower() in _SIGNS or word.islower() and not word.isascii() and word not in _BORROWED for word, first in words):
        return next((word for word, first in words if word.lower() not in _HARMLESS and (first or not word[0].isupper())), "")
    return ""
