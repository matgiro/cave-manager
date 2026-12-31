"""Serveur de la cave : API, photos et page web."""

from __future__ import annotations

import datetime as dt
import functools
import json
import logging
import os
import tempfile
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import Body, FastAPI, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from starlette.background import BackgroundTask

from . import conseils, detourage, regles
from .maj import ErreurMaj, MiseAJour
from .stockage import NOM_PHOTO, Erreur, Stockage, fichier_photo

logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cave")
STATIC = Path(__file__).parent / "static"
MAX_PHOTO = 40 * 1024**2


class Lieu(BaseModel):
    nom: str = Field(min_length=1, max_length=120)
    region: str = Field(min_length=1, max_length=60)
    lon: float | None = Field(None, ge=-180, le=180)
    lat: float | None = Field(None, ge=-85, le=85)
    approx: str = Field("", max_length=300)


class Vin(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    nom: str = Field(min_length=1, max_length=200)
    appellation: str = Field("", max_length=200)
    type: Literal[regles.TYPES]
    style: str = Field("", max_length=60)
    millesime: int | None = Field(None, ge=1800, le=2100)
    note_millesime: str = Field("", max_length=200)
    quantite: int = Field(1, ge=0, le=9999)
    debut: int | None = Field(None, ge=1900, le=2200)
    fin: int | None = Field(None, ge=1900, le=2200)
    premier: bool = False
    detail: str = Field("", max_length=2000)
    description: str = Field("", max_length=2000)
    accords: str = Field("", max_length=2000)
    lieu: Lieu

    @model_validator(mode="after")
    def ordre(self):
        if self.debut and self.fin and self.debut > self.fin:
            raise ValueError("la période se termine avant de commencer")
        return self


class Mouvement(BaseModel):
    delta: int = Field(ge=-999, le=999)
    note: str = Field("", max_length=1000)


def cree(donnees: Path | None = None, racine: Path | None = None, maintenant=None, outil=None) -> FastAPI:
    tz = ZoneInfo(os.environ.get("TZ") or "Europe/Paris")
    maintenant = maintenant or (lambda: dt.datetime.now(tz).replace(tzinfo=None))
    donnees = Path(donnees or os.environ.get("CAVE_DATA", "data"))
    stock = Stockage(donnees, maintenant)
    maj = MiseAJour(racine or os.environ.get("CAVE_RACINE", "/cave"), donnees)
    outil = outil or functools.partial(detourage.dans_un_autre_processus, donnees / "modeles" / "silueta.onnx")
    fin, photo_recue = threading.Event(), threading.Event()

    def atelier():
        """Détoure les photos une par une, en arrière-plan ; reprend au démarrage celles qui restaient."""
        while not fin.is_set():
            photo_recue.clear()
            try:
                if stock.detoure_suivante(outil):
                    continue
            except Exception:
                log.exception("Détourage")
            photo_recue.wait(600)

    def veille():
        """Toutes les demi-heures : sauvegarde du jour et, la nuit, mise à jour."""
        if fin.wait(60):
            return
        maj.confirme()
        while True:
            try:
                stock.sauvegarde()
                maj.nuit(maintenant().hour)
            except Exception:
                log.exception("Tâche de fond")
            if fin.wait(1800):
                return

    @asynccontextmanager
    async def vie(_):
        threading.Thread(target=veille, daemon=True).start()
        threading.Thread(target=atelier, daemon=True).start()
        yield
        fin.set()
        photo_recue.set()

    api = FastAPI(title="Cave", lifespan=vie, docs_url=None, redoc_url=None, openapi_url=None)

    @api.middleware("http")
    async def garde(req: Request, suite):
        # Un autre site ouvert dans le navigateur ne peut pas ajouter cet en-tête : il ne peut rien modifier
        if req.method not in ("GET", "HEAD") and req.headers.get("x-cave") != "1":
            return JSONResponse({"erreur": "Requête refusée."}, 403)
        rep = await suite(req)
        rep.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'")
        rep.headers["Cache-Control"] = "no-cache"
        return rep

    @api.exception_handler(Erreur)
    async def _erreur(_, exc):
        return JSONResponse({"erreur": str(exc)}, exc.code)

    @api.exception_handler(ErreurMaj)
    async def _erreur_maj(_, exc):
        return JSONResponse({"erreur": str(exc)}, 409)

    @api.exception_handler(RequestValidationError)
    async def _invalide(_, exc):
        e = exc.errors()[0]
        champ = " ".join(str(x) for x in e["loc"][1:])
        return JSONResponse({"erreur": f"Valeur refusée ({champ or 'période'}) : {e['msg'].removeprefix('Value error, ')}"}, 422)

    def public(v: dict, infos: dict | None = None) -> dict:
        jour = maintenant().date()
        infos = stock.infos_photos() if infos is None else infos
        return {**v, "infos": {p: infos[p] for p in v["photos"] if p in infos}, "conseil": conseils.conseil(v), "urgence": regles.urgence(v, jour), "boire": regles.texte(v, jour)}

    @api.get("/sante")
    def sante():
        return {"ok": True}

    @api.get("/api/cave")
    def cave():
        jour, infos = maintenant().date(), stock.infos_photos()
        return {"jour": jour.isoformat(), "urgences": regles.libelles(jour), "vins": [public(v, infos) for v in stock.vins()]}

    @api.post("/api/vins")
    def ajoute(vin: Vin):
        return public(stock.ajoute(vin.model_dump()))

    @api.put("/api/vins/{vid}")
    def modifie(vid: str, vin: Vin):
        return public(stock.modifie(vid, vin.model_dump()))

    @api.delete("/api/vins/{vid}")
    def supprime(vid: str):
        stock.supprime(vid)
        return {"ok": True}

    @api.post("/api/vins/{vid}/mouvements")
    def bouge(vid: str, m: Mouvement):
        if not m.delta:
            raise Erreur("Rien à changer.")
        return {"mouvement": stock.bouge(vid, m.delta, m.note), "vin": public(stock.vin(vid))}

    @api.patch("/api/mouvements/{mid}")
    def annote(mid: int, note: str = Body(embed=True, max_length=1000)):
        stock.annote(mid, note.strip())
        return {"ok": True}

    @api.delete("/api/mouvements/{mid}")
    def annule(mid: int):
        stock.annule(mid)
        return {"ok": True}

    @api.get("/api/historique")
    def historique():
        infos = stock.infos_photos()
        return [{**m, "photos": (p := json.loads(m["photos"])), "infos": {n: infos[n] for n in p if n in infos}}
                for m in stock.historique()]

    @api.post("/api/vins/{vid}/photos")
    def ajoute_photo(vid: str, photo: UploadFile):
        if (photo.size or 0) > MAX_PHOTO:
            raise Erreur("Photo trop lourde.", 413)
        vin = stock.ajoute_photo(vid, photo.file.read())
        photo_recue.set()
        return public(vin)

    @api.post("/api/photos/{nom}/detoure")
    def detoure(nom: str):
        stock.demande_detourage(nom)
        photo_recue.set()
        return {"ok": True}

    @api.post("/api/photos/{nom}/original")
    def original(nom: str):
        stock.remet_original(nom)
        return {"ok": True}

    @api.put("/api/vins/{vid}/photos")
    def change_photos(vid: str, photos: list[str] = Body(embed=True)):
        return public(stock.change_photos(vid, photos))

    @api.get("/api/export")
    def exporte():
        fd, chemin = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        stock.exporte(Path(chemin))
        return FileResponse(chemin, filename=f"cave-{maintenant().date()}.zip", media_type="application/zip",
                            background=BackgroundTask(os.unlink, chemin))

    @api.post("/api/import")
    def importe(fichier: UploadFile):
        def valide(brut):
            try:
                return Vin.model_validate(brut).model_dump()
            except ValidationError as exc:
                raise Erreur(f"Vin illisible dans le fichier : {brut.get('nom', '?')}") from exc
        return stock.importe(fichier.file, valide)

    @api.get("/api/maj")
    def etat_maj():
        return maj.etat()

    @api.post("/api/maj/verifie")
    def verifie_maj():
        return maj.verifie()

    @api.post("/api/maj/auto")
    def auto_maj(auto: bool = Body(embed=True)):
        maj.regle_auto(auto)
        return maj.etat()

    @api.post("/api/maj/installe")
    def installe_maj():
        stock.sauvegarde("avant-mise-a-jour")
        maj.installe()
        return {"ok": True}

    def image(req: Request, dossier: str, nom: str):
        chemin = fichier_photo(donnees / dossier, nom) if NOM_PHOTO.fullmatch(nom) else None
        if not chemin:
            raise Erreur("Photo introuvable.", 404)
        # Le navigateur garde l'image mais demande si elle a changé (photo remplacée sous le même nom)
        s = chemin.stat()
        entetes = {"Cache-Control": "no-cache", "ETag": f'"{s.st_mtime_ns:x}-{s.st_size:x}"'}
        if req.headers.get("if-none-match") == entetes["ETag"]:
            return Response(status_code=304, headers=entetes)
        return FileResponse(chemin, media_type="image/webp" if chemin.suffix == ".webp" else "image/jpeg", headers=entetes)

    @api.get("/photos/{nom}")
    def photo(req: Request, nom: str):
        return image(req, "photos", nom)

    @api.get("/mini/{nom}")
    def mini(req: Request, nom: str):
        return image(req, "mini", nom)

    api.mount("/", StaticFiles(directory=STATIC, html=True))
    return api
