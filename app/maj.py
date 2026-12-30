"""Mise à jour automatique, comme Pronote manager : la nuit, l'appli télécharge la branche
principale de GitHub, se remplace puis s'arrête ; Docker la relance. Si la nouvelle version ne
démarre pas, deploy/start.sh remet la précédente."""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
import os
import shutil
import threading
import urllib.request
import zipfile
from pathlib import Path

log = logging.getLogger("cave.maj")

DEPOT = os.environ.get("CAVE_DEPOT", "matgiro/cave-manager")
BRANCHE = os.environ.get("CAVE_BRANCHE", "main")
NUIT = range(3, 5)


class ErreurMaj(Exception):
    pass


def _telecharge(url: str, delai: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "cave-manager"})
    with urllib.request.urlopen(req, timeout=delai) as rep:
        return rep.read()


class MiseAJour:
    def __init__(self, racine: Path, donnees: Path, telecharge=_telecharge, quitte=None):
        self.racine = Path(racine)
        self.fichier = Path(donnees) / "mise-a-jour.json"
        self.telecharge = telecharge
        self.quitte = quitte or (lambda: threading.Timer(2, os._exit, [0]).start())
        self.verrou = threading.Lock()

    @property
    def possible(self) -> bool:
        return (self.racine / "app" / "deploy" / "start.sh").is_file()

    def _lit(self, nom: str) -> str:
        try:
            return (self.racine / nom).read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def reglages(self) -> dict:
        try:
            return {"auto": True, **json.loads(self.fichier.read_text(encoding="utf-8"))}
        except (OSError, ValueError):
            return {"auto": True}

    def _garde(self, **valeurs) -> None:
        self.fichier.write_text(json.dumps({**self.reglages(), **valeurs}), encoding="utf-8")

    def etat(self) -> dict:
        r, version = self.reglages(), self._lit("app/VERSION")
        derniere = r.get("derniere")
        return {"possible": self.possible, "auto": r["auto"], "version": version[:7],
                "nouvelle": bool(self.possible and derniere and derniere != version),
                "titre": r.get("titre", ""), "verifie": r.get("verifie", ""),
                "refusee": bool(derniere and derniere == self._lit("refusee"))}

    def regle_auto(self, auto: bool) -> None:
        self._garde(auto=auto)

    def verifie(self) -> dict:
        try:
            c = json.loads(self.telecharge(f"https://api.github.com/repos/{DEPOT}/commits/{BRANCHE}"))
            self._garde(derniere=c["sha"], titre=c["commit"]["message"].split("\n")[0][:150],
                        verifie=dt.datetime.now().isoformat(timespec="minutes"))
        except (OSError, ValueError, KeyError) as exc:
            raise ErreurMaj("GitHub ne répond pas pour le moment.") from exc
        return self.etat()

    def installe(self) -> None:
        if not self.possible:
            raise ErreurMaj("La mise à jour automatique marche seulement dans l'installation CasaOS.")
        if not self.verrou.acquire(blocking=False):
            raise ErreurMaj("Une mise à jour est déjà en cours.")
        try:
            sha = self.reglages().get("derniere")
            if not self.etat()["nouvelle"]:
                raise ErreurMaj("L'appli est déjà à jour.")
            try:
                contenu = self.telecharge(f"https://codeload.github.com/{DEPOT}/zip/{sha}")
                archive = zipfile.ZipFile(io.BytesIO(contenu))
            except (OSError, zipfile.BadZipFile) as exc:
                raise ErreurMaj("Le téléchargement a échoué.") from exc
            tmp, app, prec = self.racine / "maj", self.racine / "app", self.racine / "app.prec"
            shutil.rmtree(tmp, ignore_errors=True)
            archive.extractall(tmp)
            dossiers = [d for d in tmp.iterdir() if (d / "deploy" / "start.sh").is_file()]
            if len(dossiers) != 1:
                raise ErreurMaj("L'archive reçue de GitHub est inattendue.")
            (dossiers[0] / "VERSION").write_text(sha, encoding="utf-8")
            shutil.rmtree(prec, ignore_errors=True)
            (self.racine / "essai").write_text("0", encoding="utf-8")
            app.rename(prec)
            dossiers[0].rename(app)
            shutil.rmtree(tmp, ignore_errors=True)
            log.info("Version %s installée, redémarrage", sha[:7])
            self.quitte()
        finally:
            self.verrou.release()

    def confirme(self) -> None:
        """La version en place tourne depuis un moment : plus besoin de revenir en arrière."""
        (self.racine / "essai").unlink(missing_ok=True)

    def nuit(self, heure: int) -> None:
        if heure not in NUIT or not self.possible or not self.reglages()["auto"]:
            return
        try:
            e = self.verifie()
            if e["nouvelle"] and not e["refusee"]:
                self.installe()
        except ErreurMaj as exc:
            log.warning("Mise à jour : %s", exc)
