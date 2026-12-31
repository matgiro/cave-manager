"""Inventaire (SQLite) et photos, dans le dossier de données du serveur."""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
import re
import shutil
import sqlite3
import threading
import unicodedata
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

from PIL import Image, ImageOps

from .detourage import Echec

log = logging.getLogger("cave.photos")

SCHEMA = """
CREATE TABLE IF NOT EXISTS vins (
  id TEXT PRIMARY KEY, nom TEXT NOT NULL, appellation TEXT NOT NULL DEFAULT '', type TEXT NOT NULL,
  style TEXT NOT NULL DEFAULT '', millesime INTEGER, note_millesime TEXT NOT NULL DEFAULT '',
  quantite INTEGER NOT NULL DEFAULT 0 CHECK (quantite >= 0), debut INTEGER, fin INTEGER,
  premier INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT '', lieu TEXT NOT NULL,
  photos TEXT NOT NULL DEFAULT '[]', description TEXT NOT NULL DEFAULT '', accords TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS mouvements (
  id INTEGER PRIMARY KEY AUTOINCREMENT, vin TEXT NOT NULL REFERENCES vins(id) ON DELETE CASCADE,
  delta INTEGER NOT NULL, quand TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
-- etat : attente, fait, echec (message dans erreur) ou original (photo laissée telle quelle)
CREATE TABLE IF NOT EXISTS detourages (nom TEXT PRIMARY KEY, etat TEXT NOT NULL, erreur TEXT NOT NULL DEFAULT '');
"""
CHAMPS = ("nom", "appellation", "type", "style", "millesime", "note_millesime", "quantite",
          "debut", "fin", "premier", "detail", "lieu", "photos", "description", "accords")
TEXTES = ("description", "accords")  # ajoutés après la première version
FORMATS = (".webp", ".jpg")  # .jpg : photos enregistrées par la première version
NOM_PHOTO = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}")
FORMAT = 2  # 2 : photos en .webp, que la première version (1) importerait sans les voir
MAX_IMPORT = 2 * 1024**3  # taille décompressée


class Erreur(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def slug(texte: str) -> str:
    t = unicodedata.normalize("NFD", texte.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60].strip("-") or "vin"


def fichier_photo(dossier: Path, nom: str) -> Path | None:
    return next((f for f in (dossier / (nom + ext) for ext in FORMATS) if f.is_file()), None)


class Stockage:
    def __init__(self, dossier: Path, maintenant=dt.datetime.now):
        self.dossier = Path(dossier)
        self.photos = self.dossier / "photos"
        self.mini = self.dossier / "mini"
        self.originaux = self.dossier / "originaux"  # photos avant détourage
        self.sauvegardes = self.dossier / "sauvegardes"
        for d in (self.photos, self.mini, self.originaux, self.sauvegardes):
            d.mkdir(parents=True, exist_ok=True)
        self.base = self.dossier / "cave.db"
        self.maintenant = maintenant
        self.verrou = threading.RLock()
        with self._bd() as bd:
            bd.executescript(SCHEMA)
            presents = {r["name"] for r in bd.execute("PRAGMA table_info(vins)")}
            for c in TEXTES:
                if c not in presents:
                    bd.execute(f"ALTER TABLE vins ADD COLUMN {c} TEXT NOT NULL DEFAULT ''")
        self._recense()

    def _bd(self):
        """Connexion fermée à la sortie ; tout est validé ensemble, ou rien."""
        stock = self

        class Session:
            def __enter__(self):
                stock.verrou.acquire()
                try:
                    self.bd = sqlite3.connect(stock.base)
                    self.bd.row_factory = sqlite3.Row
                    self.bd.execute("PRAGMA foreign_keys=ON")
                except BaseException:
                    stock.verrou.release()
                    raise
                return self.bd

            def __exit__(self, typ, *_):
                try:
                    self.bd.rollback() if typ else self.bd.commit()
                finally:
                    self.bd.close()
                    stock.verrou.release()

        return Session()

    # ---------- lecture ----------

    @staticmethod
    def _vin(ligne) -> dict:
        v = dict(ligne)
        v["lieu"], v["photos"], v["premier"] = json.loads(v["lieu"]), json.loads(v["photos"]), bool(v["premier"])
        return v

    def vins(self) -> list[dict]:
        with self._bd() as bd:
            return [self._vin(r) for r in bd.execute("SELECT * FROM vins ORDER BY nom, millesime")]

    def vin(self, vid: str) -> dict:
        with self._bd() as bd:
            r = bd.execute("SELECT * FROM vins WHERE id=?", (vid,)).fetchone()
        if not r:
            raise Erreur("Ce vin n'existe plus.", 404)
        return self._vin(r)

    def historique(self, limite: int = 300) -> list[dict]:
        with self._bd() as bd:
            return [dict(r) for r in bd.execute(
                "SELECT m.id, m.vin, m.delta, m.quand, m.note, v.nom, v.appellation, v.millesime, v.photos "
                "FROM mouvements m JOIN vins v ON v.id=m.vin ORDER BY m.id DESC LIMIT ?", (limite,))]

    # ---------- écriture ----------

    @staticmethod
    def _valeurs(vin: dict) -> list:
        return [json.dumps(vin[c], ensure_ascii=False) if c in ("lieu", "photos")
                else int(vin[c]) if c == "premier" else vin[c] for c in CHAMPS]

    def _insere(self, bd, vid: str, vin: dict) -> None:
        bd.execute(f"INSERT INTO vins (id,{','.join(CHAMPS)}) VALUES (?{',?' * len(CHAMPS)})",
                   [vid, *self._valeurs(vin)])

    def _mouvement(self, bd, vid: str, delta: int, note: str = "") -> int:
        return bd.execute("INSERT INTO mouvements (vin,delta,quand,note) VALUES (?,?,?,?)",
                          (vid, delta, self.maintenant().isoformat(timespec="seconds"), note)).lastrowid

    def ajoute(self, vin: dict) -> dict:
        base = slug(f"{vin['nom']} {vin.get('millesime') or ''}")
        with self._bd() as bd:
            pris = {r[0] for r in bd.execute("SELECT id FROM vins")}
            vid, n = base, 2
            while vid in pris:
                vid, n = f"{base}-{n}", n + 1
            self._insere(bd, vid, {**vin, "photos": []})
            if vin["quantite"]:
                self._mouvement(bd, vid, vin["quantite"])
        return self.vin(vid)

    def modifie(self, vid: str, vin: dict) -> dict:
        """Tout sauf les photos. Une quantité corrigée est notée dans l'historique."""
        champs = [c for c in CHAMPS if c != "photos"]
        with self._bd() as bd:
            avant = self.vin(vid)
            complet = {**vin, "photos": avant["photos"]}
            valeurs = dict(zip(CHAMPS, self._valeurs(complet)))
            bd.execute(f"UPDATE vins SET {','.join(c + '=?' for c in champs)} WHERE id=?",
                       [*(valeurs[c] for c in champs), vid])
            if vin["quantite"] != avant["quantite"]:
                self._mouvement(bd, vid, vin["quantite"] - avant["quantite"], "Quantité corrigée")
        return self.vin(vid)

    def bouge(self, vid: str, delta: int, note: str = "") -> int:
        with self._bd() as bd:
            if self.vin(vid)["quantite"] + delta < 0:
                raise Erreur("Il n'en reste pas assez.", 409)
            bd.execute("UPDATE vins SET quantite=quantite+? WHERE id=?", (delta, vid))
            return self._mouvement(bd, vid, delta, note)

    def annote(self, mid: int, note: str) -> None:
        with self._bd() as bd:
            if not bd.execute("UPDATE mouvements SET note=? WHERE id=?", (note, mid)).rowcount:
                raise Erreur("Ce mouvement n'existe plus.", 404)

    def annule(self, mid: int) -> None:
        with self._bd() as bd:
            m = bd.execute("SELECT vin, delta FROM mouvements WHERE id=?", (mid,)).fetchone()
            if not m:
                raise Erreur("Ce mouvement est déjà annulé.", 404)
            if self.vin(m["vin"])["quantite"] - m["delta"] < 0:
                raise Erreur("Impossible : ces bouteilles ont déjà été sorties.", 409)
            bd.execute("UPDATE vins SET quantite=quantite-? WHERE id=?", (m["delta"], m["vin"]))
            bd.execute("DELETE FROM mouvements WHERE id=?", (mid,))

    def supprime(self, vid: str) -> None:
        photos = self.vin(vid)["photos"]
        with self._bd() as bd:
            bd.execute("DELETE FROM vins WHERE id=?", (vid,))
        self._efface(photos)

    # ---------- photos ----------

    def _efface(self, noms) -> None:
        for n in noms:
            with self._bd() as bd:
                bd.execute("DELETE FROM detourages WHERE nom=?", (n,))
            for ext in FORMATS:
                (self.originaux / (n + ext)).unlink(missing_ok=True)
                (self.photos / (n + ext)).unlink(missing_ok=True)
                (self.mini / (n + ext)).unlink(missing_ok=True)

    @staticmethod
    def _ecrit_photo(contenu: bytes, photos: Path, mini: Path, nom: str) -> None:
        """Redressée, réduite et sans métadonnées (la position GPS disparaît). Un fond transparent est gardé."""
        try:
            with Image.open(io.BytesIO(contenu)) as brute:
                img = ImageOps.exif_transpose(brute)
                img = img.convert("RGBA" if img.has_transparency_data else "RGB")
        except Exception as exc:  # Pillow lève des erreurs très diverses sur une image abîmée
            raise Erreur("Cette photo n'est pas lisible.") from exc
        img.thumbnail((1600, 1600))
        img.info.clear()
        ImageOps.fit(img, (420, 560)).save(mini / f"{nom}.webp", quality=80)
        img.save(photos / f"{nom}.webp", quality=85)

    def ajoute_photo(self, vid: str, contenu: bytes) -> dict:
        self.vin(vid)
        nom = f"{vid[:60]}-{uuid.uuid4().hex[:8]}"
        self._ecrit_photo(contenu, self.photos, self.mini, nom)
        try:
            with self._bd() as bd:
                photos = self.vin(vid)["photos"] + [nom]
                bd.execute("UPDATE vins SET photos=? WHERE id=?", (json.dumps(photos), vid))
                if not self._transparente(self.photos / f"{nom}.webp"):
                    bd.execute("INSERT INTO detourages (nom,etat) VALUES (?,'attente')", (nom,))
        except Erreur:
            self._efface([nom])
            raise
        return self.vin(vid)

    def change_photos(self, vid: str, photos: list[str]) -> dict:
        """Nouvel ordre (la première sert de vignette) ; une photo absente de la liste est effacée."""
        with self._bd() as bd:
            avant = self.vin(vid)["photos"]
            if len(set(photos)) != len(photos) or not set(photos) <= set(avant):
                raise Erreur("Liste de photos inattendue.")
            bd.execute("UPDATE vins SET photos=? WHERE id=?", (json.dumps(photos), vid))
        self._efface(set(avant) - set(photos))
        return self.vin(vid)

    # ---------- détourage ----------

    @staticmethod
    def _transparente(fichier: Path) -> bool:
        with Image.open(fichier) as img:
            return img.has_transparency_data

    def _recense(self) -> None:
        """Photos arrivées sans passer par le détourage (import, première version de l'appli)."""
        with self._bd() as bd:
            connues = {r[0] for r in bd.execute("SELECT nom FROM detourages")}
            for nom in {p for v in self.vins() for p in v["photos"]} - connues:
                fichier = fichier_photo(self.photos, nom)
                if fichier_photo(self.originaux, nom):
                    bd.execute("INSERT INTO detourages (nom,etat) VALUES (?,'fait')", (nom,))
                elif fichier and not self._transparente(fichier):
                    bd.execute("INSERT INTO detourages (nom,etat) VALUES (?,'original')", (nom,))

    def infos_photos(self) -> dict[str, dict]:
        """Pour chaque photo : version du fichier (elle change avec l'image) et état du détourage."""
        with self._bd() as bd:
            etats = {r["nom"]: {"etat": r["etat"], "erreur": r["erreur"]} for r in bd.execute("SELECT * FROM detourages")}
            infos = {}
            for nom in {p for v in self.vins() for p in v["photos"]}:
                f = fichier_photo(self.photos, nom)
                infos[nom] = {"v": f.stat().st_mtime_ns // 1_000_000 if f else 0, "etat": "", "erreur": "",
                              **etats.get(nom, {})}
            return infos

    def _etat(self, bd, nom: str) -> str:
        r = bd.execute("SELECT etat FROM detourages WHERE nom=?", (nom,)).fetchone()
        if not r:
            raise Erreur("Cette photo n'existe plus ou est déjà sans fond.", 404)
        return r["etat"]

    def demande_detourage(self, nom: str) -> None:
        with self._bd() as bd:
            if self._etat(bd, nom) != "fait":
                bd.execute("UPDATE detourages SET etat='attente', erreur='' WHERE nom=?", (nom,))

    def remet_original(self, nom: str) -> None:
        with self._bd() as bd:
            self._etat(bd, nom)
            if original := fichier_photo(self.originaux, nom):
                self._ecrit_photo(original.read_bytes(), self.photos, self.mini, nom)
                original.unlink()
            bd.execute("UPDATE detourages SET etat='original', erreur='' WHERE nom=?", (nom,))

    def detoure_suivante(self, outil) -> bool:
        """Traite une photo en attente. `outil(entree, sortie)` écrit l'image détourée ou lève Echec."""
        with self._bd() as bd:
            r = bd.execute("SELECT nom FROM detourages WHERE etat='attente' ORDER BY rowid LIMIT 1").fetchone()
        if not r:
            return False
        nom, erreur, travail = r["nom"], "", self.dossier / "detourage"
        shutil.rmtree(travail, ignore_errors=True)
        travail.mkdir()
        try:
            source = fichier_photo(self.photos, nom)
            if not source:
                raise Echec("La photo a disparu.")
            shutil.copy2(source, travail / source.name)
            outil(travail / source.name, travail / "sortie.webp")  # long : la cave reste utilisable
            (travail / "mini").mkdir()
            (travail / "photos").mkdir()
            self._ecrit_photo((travail / "sortie.webp").read_bytes(), travail / "photos", travail / "mini", nom)
        except Echec as exc:
            erreur = str(exc)
        except Exception:
            log.exception("Détourage de %s", nom)
            erreur = "Le serveur n'a pas réussi à traiter la photo."
        with self._bd() as bd:
            # La photo a pu être enlevée, ou l'original redemandé, pendant le calcul
            r = bd.execute("SELECT etat FROM detourages WHERE nom=?", (nom,)).fetchone()
            if r and r["etat"] == "attente":
                if not erreur:
                    source.rename(self.originaux / source.name)
                    (self.mini / source.name).unlink(missing_ok=True)
                    for d in ("photos", "mini"):
                        (travail / d / f"{nom}.webp").rename(self.dossier / d / f"{nom}.webp")
                bd.execute("UPDATE detourages SET etat=?, erreur=? WHERE nom=?",
                           ("echec" if erreur else "fait", erreur, nom))
        shutil.rmtree(travail, ignore_errors=True)
        return True

    # ---------- sauvegarde, export, import ----------

    def sauvegarde(self, nom: str | None = None, garde: int = 14) -> Path:
        """Copie de l'inventaire (sans les photos), une par jour, les 14 dernières."""
        cible = self.sauvegardes / f"cave-{nom or self.maintenant().date().isoformat()}.db"
        with self._bd() as bd, closing(sqlite3.connect(cible)) as copie:
            bd.backup(copie)
        if not nom:
            for vieux in sorted(self.sauvegardes.glob("cave-2???-??-??.db"))[:-garde]:
                vieux.unlink()
        return cible

    def exporte(self, cible: Path) -> None:
        with self._bd() as bd:
            vins = self.vins()
            mouvements = [dict(r) for r in bd.execute("SELECT vin,delta,quand,note FROM mouvements ORDER BY id")]
            with zipfile.ZipFile(cible, "w", zipfile.ZIP_STORED) as z:
                z.writestr("cave.json", json.dumps({"format": FORMAT, "vins": vins, "mouvements": mouvements},
                                                   ensure_ascii=False, indent=1))
                for v in vins:
                    for p in v["photos"]:
                        if f := fichier_photo(self.photos, p):
                            z.write(f, f"photos/{f.name}")
                        if f := fichier_photo(self.originaux, p):
                            z.write(f, f"originaux/{f.name}")

    def _change_images(self, z, images: dict[str, str]) -> int:
        """Remplace les images déjà dans la cave par celles du même nom, sans toucher à l'inventaire."""
        with self.verrou:
            connues = {p for v in self.vins() for p in v["photos"]} & set(images)
            if not connues:
                raise Erreur("Aucune de ces photos ne correspond à un vin de la cave.")
            neuf, anciennes = self.dossier / "import", self.sauvegardes / "photos-remplacees"
            shutil.rmtree(neuf, ignore_errors=True)
            try:
                for d in (neuf / "photos", neuf / "mini", anciennes):
                    d.mkdir(parents=True, exist_ok=True)
                for p in connues:
                    self._ecrit_photo(z.read(images[p]), neuf / "photos", neuf / "mini", p)
                for p in connues:
                    if avant := fichier_photo(self.photos, p):
                        shutil.copy2(avant, anciennes)
                    self._efface([p])
                    for d in ("photos", "mini"):
                        (neuf / d / f"{p}.webp").rename(self.dossier / d / f"{p}.webp")
                self._recense()
            finally:
                shutil.rmtree(neuf, ignore_errors=True)
        return len(connues)

    def _complete_textes(self, textes: dict) -> int:
        """Remplit descriptions et plats encore vides. Un texte déjà écrit dans l'appli est gardé."""
        propres = {vid: {c: str(t.get(c, "")).strip()[:2000] for c in TEXTES} for vid, t in textes.items()}
        with self._bd() as bd:
            connus = [v for v in self.vins() if v["id"] in propres]
            if not connus:
                raise Erreur("Aucun de ces textes ne correspond à un vin de la cave.")
            n = 0
            for v in connus:
                neufs = {c: t for c, t in propres[v["id"]].items() if t and not v[c]}
                for c, t in neufs.items():
                    bd.execute(f"UPDATE vins SET {c}=? WHERE id=?", (t, v["id"]))
                n += bool(neufs)
        return n

    def importe(self, fichier, valide) -> dict:
        """Remplace toute la cave par un export ou, si le fichier n'a que des photos ou des textes, seulement ceux-ci.
        Rien ne change si le fichier est mauvais."""
        try:
            z = zipfile.ZipFile(fichier)
            infos = {i.filename: i for i in z.infolist()}
            if sum(i.file_size for i in infos.values()) > MAX_IMPORT:
                raise Erreur("Fichier trop gros.")
            images = {Path(n).stem: n for n in infos if re.fullmatch(r"photos/[^/]+\.(webp|jpg)", n)}
            if "cave.json" not in infos and "textes.json" in infos:
                return {"textes": self._complete_textes(json.loads(z.read("textes.json")))}
            if "cave.json" not in infos and images:
                return {"photos": self._change_images(z, images)}
            avant = {Path(n).stem: n for n in infos if re.fullmatch(r"originaux/[^/]+\.(webp|jpg)", n)}
            donnees = json.loads(z.read("cave.json"))
            if donnees.get("format") not in (1, FORMAT):
                raise Erreur("Ce fichier vient d'une version plus récente de l'appli.")
            vins = {}
            for brut in donnees["vins"]:
                vid = brut["id"]
                photos = [p for p in brut.get("photos", []) if p in images]
                if not NOM_PHOTO.fullmatch(vid) or vid in vins or not all(NOM_PHOTO.fullmatch(p) for p in photos):
                    raise Erreur("Ce fichier n'est pas un export de la cave.")
                vins[vid] = {**valide(brut), "photos": photos}
            mouvements = [(m["vin"], int(m["delta"]), str(m["quand"]), str(m.get("note", "")))
                          for m in donnees.get("mouvements", []) if m["vin"] in vins]
        except Erreur:
            raise
        except (zipfile.BadZipFile, KeyError, ValueError, TypeError, AttributeError) as exc:
            raise Erreur("Ce fichier n'est pas un export de la cave.") from exc

        # Les photos sont préparées à côté, puis échangées avec les anciennes en une fois
        neuf = self.dossier / "import"
        shutil.rmtree(neuf, ignore_errors=True)
        try:
            for d in ("photos", "mini", "originaux", "rien"):
                (neuf / d).mkdir(parents=True)
            for v in vins.values():
                for p in v["photos"]:
                    self._ecrit_photo(z.read(images[p]), neuf / "photos", neuf / "mini", p)
                    if p in avant:
                        self._ecrit_photo(z.read(avant[p]), neuf / "originaux", neuf / "rien", p)
            with self.verrou:
                self.sauvegarde("avant-import")
                with self._bd() as bd:
                    bd.execute("DELETE FROM mouvements")
                    bd.execute("DELETE FROM vins")
                    bd.execute("DELETE FROM detourages")
                    for vid, v in vins.items():
                        self._insere(bd, vid, v)
                    bd.executemany("INSERT INTO mouvements (vin,delta,quand,note) VALUES (?,?,?,?)", mouvements)
                    ancien = self.dossier / "photos-avant-import"
                    shutil.rmtree(ancien, ignore_errors=True)
                    self.photos.rename(ancien)
                    (neuf / "photos").rename(self.photos)
                    shutil.rmtree(self.mini, ignore_errors=True)
                    (neuf / "mini").rename(self.mini)
                    shutil.rmtree(self.originaux, ignore_errors=True)
                    (neuf / "originaux").rename(self.originaux)
                self._recense()
        finally:
            shutil.rmtree(neuf, ignore_errors=True)
        return {"vins": len(vins)}
