# -*- coding: utf-8 -*-
"""
laboge_check.py — Alerte ntfy quand une place se libère sur une page La Boge.

Lit le « Nombre de places restantes » de la page, le compare au passage précédent
(laboge_etat.json) et envoie une notification si des places apparaissent
(ou si leur nombre augmente). Une seule vérification par exécution : GitHub Actions
le relance toutes les ~10 minutes.

Le nom du topic ntfy vient du secret GitHub NTFY_TOPIC (jamais écrit dans le code).
"""

import html
import json
import os
import re
import sys
from pathlib import Path

import requests

NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
NTFY_URL = os.environ.get("NTFY_URL", "https://ntfy.sh")
PAGE = os.environ.get("LABOGE_URL", "https://www.laboge.fr/bons-plans/coeur-de-pirate")
ETAT = Path(__file__).with_name("laboge_etat.json")

HEADERS = {
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "fr-FR,fr;q=0.9",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
}


def log(msg):
    print(msg, flush=True)


def places_restantes(page_html):
    """Renvoie le nombre de places restantes de CE bon plan (entier), ou None si introuvable."""
    texte = re.sub(r"(?is)<(script|style).*?</\1>", " ", page_html)
    texte = re.sub(r"<[^>]+>", " ", texte)
    texte = re.sub(r"\s+", " ", html.unescape(texte))
    i = texte.lower().find("nombre de places restantes")
    if i == -1:
        return None
    # On ne regarde que juste après le libellé : plus bas, la page liste d'AUTRES événements.
    fenetre = texte[i + len("nombre de places restantes"): i + 120]
    m = re.search(r"(\d+)\s+places?\s+restantes?", fenetre, re.IGNORECASE)
    return int(m.group(1)) if m else None


def notifier(titre, message, lien=None, priorite=3):
    corps = {"topic": NTFY_TOPIC, "title": titre, "message": message, "priority": priorite}
    if lien:
        corps["click"] = lien
    r = requests.post(NTFY_URL, json=corps, timeout=30)
    if r.status_code >= 400:
        log(f"Erreur ntfy HTTP {r.status_code} : {r.text[:150]}")


def charger():
    try:
        return json.loads(ETAT.read_text(encoding="utf-8")).get("places")
    except (OSError, json.JSONDecodeError):
        return None


def sauver(n):
    ETAT.write_text(json.dumps({"places": n}, indent=2), encoding="utf-8")


def main():
    if not NTFY_TOPIC:
        log("ERREUR : le secret NTFY_TOPIC est vide ou absent.")
        sys.exit(1)

    try:
        r = requests.get(PAGE, headers=HEADERS, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        log(f"ERREUR en lisant la page La Boge : {e}")
        sys.exit(1)

    n = places_restantes(r.text)
    if n is None:
        log("ERREUR : « Nombre de places restantes » introuvable (la page a peut-être changé).")
        notifier("Alerte La Boge : problème",
                 "Je ne trouve plus le nombre de places sur la page. Vérifie-la à la main.",
                 PAGE, 4)
        sys.exit(1)

    avant = charger()
    if avant is None:
        log(f"Premier passage : {n} place(s) restante(s).")
        notifier("Alerte La Boge active",
                 f"Cœur de Pirate : {n} place(s) restante(s) pour l'instant.", PAGE)
        if n > 0:
            notifier("Des places sont disponibles !", f"{n} place(s) restante(s). Réserve vite !",
                     PAGE, 5)
    elif n > 0 and n > avant:
        log(f"PLACES DISPONIBLES : {avant} -> {n}")
        notifier("Place dispo : Cœur de Pirate !",
                 f"{n} place(s) restante(s) sur La Boge. Va réserver vite !", PAGE, 5)
    else:
        log(f"Rien de nouveau ({n} place(s), avant : {avant}).")
    sauver(n)


if __name__ == "__main__":
    main()
