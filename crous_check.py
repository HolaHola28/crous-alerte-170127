# -*- coding: utf-8 -*-
"""
crous_check.py — version GitHub Actions de l'alerte Crous (une seule vérification par exécution).

GitHub lance ce script toutes les ~10 minutes. Il compare les logements en ligne
avec ceux déjà vus (logements_vus.json, sauvegardé dans le dépôt) et envoie une
notification ntfy pour chaque NOUVEAU logement.

Le nom du topic ntfy n'est PAS écrit ici : il vient du secret GitHub NTFY_TOPIC.
"""

import json
import os
import sys
from pathlib import Path

import requests

NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
SEARCH_ID = int(os.environ.get("SEARCH_ID", "48"))

# Zone surveillée : Paris est + proche banlieue est (Nord-Ouest puis Sud-Est)
LON_OUEST = float(os.environ.get("LON_OUEST", "2.25"))
LAT_NORD = float(os.environ.get("LAT_NORD", "48.92"))
LON_EST = float(os.environ.get("LON_EST", "2.50"))
LAT_SUD = float(os.environ.get("LAT_SUD", "48.80"))

NTFY_URL = os.environ.get("NTFY_URL", "https://ntfy.sh")
BASE = "https://trouverunlogement.lescrous.fr"
API_URL = f"{BASE}/api/fr/search/{SEARCH_ID}"
FICHE_URL = BASE + "/tools/{sid}/accommodations/{iid}"
ETAT = Path(__file__).with_name("logements_vus.json")

HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Origin": BASE,
    "Referer": BASE + "/",
}


def log(msg):
    print(msg, flush=True)


def payload(page=1):
    return {
        "idTool": SEARCH_ID,
        "need_aggregation": True,
        "page": page,
        "pageSize": 200,
        "sector": None,
        "occupationModes": [],
        "location": [
            {"lon": LON_OUEST, "lat": LAT_NORD},
            {"lon": LON_EST, "lat": LAT_SUD},
        ],
        "residence": None,
        "precision": 7,
        "equipment": [],
        "price": {"min": 0, "max": 10000000},
        "toolMechanism": "residual",
    }


def recuperer():
    items, page = [], 1
    while True:
        r = requests.post(API_URL, json=payload(page), headers=HEADERS, timeout=30)
        r.raise_for_status()
        res = r.json().get("results") or {}
        page_items = res.get("items") or []
        items.extend(page_items)
        total = res.get("total", 0)
        if isinstance(total, dict):
            total = total.get("value", 0)
        if not page_items or len(items) >= int(total) or page >= 20:
            return items
        page += 1


def infos(item):
    nom = item.get("label") or "Logement"
    res = item.get("residence")
    residence = res.get("label") if isinstance(res, dict) else "?"
    loyer = "?"
    try:
        rent = (item.get("occupationModes") or [{}])[0].get("rent") or {}
        if rent.get("min") is not None:
            lo = rent["min"] / 100
            hi = rent.get("max", rent["min"]) / 100
            loyer = f"{lo:.0f} €" if lo == hi else f"{lo:.0f}–{hi:.0f} €"
    except (TypeError, IndexError, KeyError):
        pass
    return item.get("id"), nom, residence or "?", loyer


def notifier(titre, message, lien=None, priorite=3):
    corps = {"topic": NTFY_TOPIC, "title": titre, "message": message, "priority": priorite}
    if lien:
        corps["click"] = lien
    r = requests.post(NTFY_URL, json=corps, timeout=30)
    if r.status_code >= 400:
        log(f"Erreur ntfy HTTP {r.status_code} : {r.text[:150]}")


def charger():
    try:
        d = json.loads(ETAT.read_text(encoding="utf-8"))
        if d.get("search_id") == SEARCH_ID:
            return set(d.get("ids", []))
    except (OSError, json.JSONDecodeError):
        pass
    return None  # premier passage (ou phase changée)


def sauver(ids):
    ETAT.write_text(
        json.dumps({"search_id": SEARCH_ID, "ids": sorted(ids)}, indent=2),
        encoding="utf-8",
    )


def main():
    if not NTFY_TOPIC:
        log("ERREUR : le secret NTFY_TOPIC est vide ou absent (Settings > Secrets and variables > Actions).")
        sys.exit(1)

    vus = charger()
    try:
        items = recuperer()
    except (requests.RequestException, ValueError) as e:
        log(f"ERREUR en interrogeant le site du Crous : {e}")
        sys.exit(1)

    actuels = {i["id"] for i in items if i.get("id") is not None}

    if vus is None:
        sauver(actuels)
        log(f"Premier passage : {len(actuels)} logement(s) déjà en ligne, enregistrés.")
        notifier("Alerte Crous active",
                 f"{len(actuels)} logement(s) actuellement en ligne dans ta zone. "
                 "Tu seras prévenue des nouveaux.", BASE)
        return

    nouveaux = actuels - vus
    for it in items:
        iid, nom, residence, loyer = infos(it)
        if iid in nouveaux:
            log(f"NOUVEAU : {nom} | {residence} | {loyer}")
            notifier(f"Nouveau logement Crous : {nom}",
                     f"Résidence : {residence}\nLoyer : {loyer}",
                     FICHE_URL.format(sid=SEARCH_ID, iid=iid), 5)
    if not nouveaux:
        log(f"Rien de nouveau ({len(actuels)} en ligne).")
    sauver(vus | nouveaux)


if __name__ == "__main__":
    main()
