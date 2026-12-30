"""Quand boire quoi : urgence et texte calculés à partir des années, donc toujours à jour."""

from __future__ import annotations

import datetime as dt

TYPES = ("rouge", "blanc", "rose", "champagne", "petillant", "hors-vin")
MOIS_BASCULE = 9  # à partir de septembre, un vin « avant la fin de l'année » devient « tout de suite »


def echeance(jour: dt.date) -> int:
    """Prochaine fin d'année qui laisse encore du temps."""
    return jour.year if jour.month < MOIS_BASCULE else jour.year + 1


def libelles(jour: dt.date) -> dict[int, str]:
    a = echeance(jour)
    return {1: "Tout de suite", 2: f"Avant fin {a}", 3: f"Avant fin {a + 1}",
            4: "Prêts, sans urgence", 5: "À laisser dormir", 0: "Hors vin"}


def urgence(vin: dict, jour: dt.date) -> int:
    if vin["type"] == "hors-vin":
        return 0
    if vin.get("premier"):
        return 1
    if vin.get("debut") and vin["debut"] > jour.year:
        return 5
    fin, a = vin.get("fin"), echeance(jour)
    if fin is None:
        return 4
    return 1 if fin < a else 2 if fin == a else 3 if fin == a + 1 else 4


def texte(vin: dict, jour: dt.date) -> str:
    debut, fin = vin.get("debut"), vin.get("fin")
    if fin is None and not vin.get("premier"):
        if debut and debut > jour.year:
            return f"À partir de {debut}"
        return "Sans limite" if vin["type"] == "hors-vin" else "Période à préciser"
    u = urgence({**vin, "type": "rouge"}, jour)
    if u == 1:
        return "Tout de suite"
    if u == 5:
        return f"{debut} à {fin}" if debut != fin else f"En {fin}"
    return f"Maintenant, avant fin {fin}" if u in (2, 3) else f"Maintenant à {fin}"
