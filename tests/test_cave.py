import datetime as dt
import io
import json
import shutil
import sqlite3
import subprocess
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient
from PIL import Image

from app import conseils, regles
from app.conseils import conseil
from app.detourage import Echec, contour
from app.main import cree
from app.maj import ErreurMaj, MiseAJour
from app.stockage import Stockage

RACINE = Path(__file__).parent.parent
JOUR = dt.datetime(2026, 12, 30, 20, 0)
LIEU = {"nom": "Brouilly", "region": "Beaujolais", "lon": 4.65, "lat": 46.11}
VIN = {"nom": "Domaine Test", "appellation": "Brouilly", "type": "rouge", "millesime": 2024,
       "quantite": 3, "fin": 2029, "lieu": LIEU}


def rate(entree, sortie):
    raise Echec("Pas net.")


def reussit(entree, sortie):
    Image.new("RGBA", (900, 1200), (0, 0, 0, 0)).save(sortie, "WEBP")


@pytest.fixture
def client(tmp_path):
    with TestClient(cree(tmp_path / "data", tmp_path / "racine", lambda: JOUR, rate), headers={"X-Cave": "1"}) as c:
        yield c


@pytest.fixture
def atelier(tmp_path):
    with TestClient(cree(tmp_path / "data", tmp_path / "racine", lambda: JOUR, reussit), headers={"X-Cave": "1"}) as c:
        yield c


def cave(client):
    """Les vins, sans l'état des photos, qui change en arrière-plan."""
    return [{k: v for k, v in x.items() if k != "infos"} for x in client.get("/api/cave").json()["vins"]]


def attend(client, etat):
    for _ in range(200):
        infos = client.get("/api/cave").json()["vins"][0]["infos"]
        if all(i["etat"] == etat for i in infos.values()):
            return infos
        time.sleep(0.02)
    raise AssertionError(infos)


def coin(client, nom, dossier="photos"):
    return Image.open(io.BytesIO(client.get(f"/{dossier}/{nom}").content)).convert("RGBA").getpixel((5, 5))


def jpeg(taille=(3000, 2000), couleur="red", exif=None):
    f = io.BytesIO()
    Image.new("RGB", taille, couleur).save(f, "JPEG", **({"exif": exif} if exif else {}))
    return f.getvalue()


def envoie(client, vid, contenu):
    return client.post(f"/api/vins/{vid}/photos", files={"photo": ("p.jpg", contenu)})


# ---------- règles ----------

@pytest.mark.parametrize("vin,attendu", [
    ({"fin": 2026}, 1), ({"fin": 2027}, 2), ({"fin": 2028}, 3), ({"fin": 2029}, 4),
    ({"debut": 2027, "fin": 2031}, 5), ({"fin": 2027, "premier": True}, 1), ({}, 4),
    ({"type": "hors-vin", "fin": 2027}, 0)])
def test_urgence(vin, attendu):
    assert regles.urgence({"type": "rouge", **vin}, JOUR.date()) == attendu


def test_urgence_avance_avec_le_temps():
    v = {"type": "rouge", "debut": 2027, "fin": 2028}
    dates = [dt.date(2026, 12, 31), dt.date(2027, 1, 1), dt.date(2027, 9, 1), dt.date(2028, 8, 31), dt.date(2028, 9, 1)]
    assert [regles.urgence(v, d) for d in dates] == [5, 3, 2, 2, 1]
    assert regles.libelles(dates[1])[2] == "Avant fin 2027"


# ---------- inventaire ----------

def test_ajout_sortie_annulation(client):
    v = client.post("/api/vins", json=VIN).json()
    assert v["id"] == "domaine-test-2024" and v["boire"] == "Maintenant à 2029"
    r = client.post(f"/api/vins/{v['id']}/mouvements", json={"delta": -1}).json()
    assert r["vin"]["quantite"] == 2
    client.patch(f"/api/mouvements/{r['mouvement']}", json={"note": "Très bon"})
    assert client.get("/api/historique").json()[0]["note"] == "Très bon"
    assert client.delete(f"/api/mouvements/{r['mouvement']}").status_code == 200
    assert client.delete(f"/api/mouvements/{r['mouvement']}").status_code == 404
    assert client.get("/api/cave").json()["vins"][0]["quantite"] == 3


def test_jamais_negatif(client):
    vid = client.post("/api/vins", json={**VIN, "quantite": 1}).json()["id"]
    assert client.post(f"/api/vins/{vid}/mouvements", json={"delta": -2}).status_code == 409
    client.post(f"/api/vins/{vid}/mouvements", json={"delta": -1})
    ajout = client.get("/api/historique").json()[-1]
    assert client.delete(f"/api/mouvements/{ajout['id']}").status_code == 409


def test_meme_vin_deux_fois(client):
    ids = [client.post("/api/vins", json=VIN).json()["id"] for _ in range(2)]
    assert ids == ["domaine-test-2024", "domaine-test-2024-2"]


def test_modification_et_suppression(client):
    vid = client.post("/api/vins", json=VIN).json()["id"]
    envoie(client, vid, jpeg())
    v = client.put(f"/api/vins/{vid}", json={**VIN, "nom": "Autre", "quantite": 5}).json()
    assert v["nom"] == "Autre" and len(v["photos"]) == 1
    assert client.get("/api/historique").json()[0]["delta"] == 2
    photo = v["photos"][0]
    client.delete(f"/api/vins/{vid}")
    assert client.get("/api/cave").json()["vins"] == [] and client.get("/api/historique").json() == []
    assert client.get(f"/photos/{photo}").status_code == 404


@pytest.mark.parametrize("faux", [{"nom": " "}, {"type": "bière"}, {"quantite": -1}, {"debut": 2030}, {"lieu": None}])
def test_valeurs_refusees(client, faux):
    r = client.post("/api/vins", json={**VIN, **faux})
    assert r.status_code == 422 and r.json()["erreur"]


def test_autre_site_refuse(client):
    assert client.post("/api/vins", json=VIN, headers={"X-Cave": ""}).status_code == 403


# ---------- photos ----------

def test_photo_reduite_redressee_sans_gps(client, tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6  # photo prise téléphone debout
    exif[0x010F] = "Marque"
    vid = client.post("/api/vins", json=VIN).json()["id"]
    nom = envoie(client, vid, jpeg(exif=exif)).json()["photos"][0]
    img = Image.open(io.BytesIO(client.get(f"/photos/{nom}").content))
    assert img.height == 1600 and img.width < img.height and not img.getexif()
    assert Image.open(io.BytesIO(client.get(f"/mini/{nom}").content)).size == (420, 560)


def test_photos_ordre_et_retrait(client):
    vid = client.post("/api/vins", json=VIN).json()["id"]
    envoie(client, vid, jpeg())
    a, b = envoie(client, vid, jpeg()).json()["photos"]
    assert client.put(f"/api/vins/{vid}/photos", json={"photos": [b, a]}).json()["photos"] == [b, a]
    client.put(f"/api/vins/{vid}/photos", json={"photos": [b]})
    assert client.get(f"/photos/{a}").status_code == 404
    assert client.put(f"/api/vins/{vid}/photos", json={"photos": ["../cave"]}).status_code == 400
    assert envoie(client, vid, b"pas une image").status_code == 400


# ---------- détourage ----------

def test_detourage_et_retour_a_l_original(atelier, tmp_path):
    vid = atelier.post("/api/vins", json=VIN).json()["id"]
    v = envoie(atelier, vid, jpeg()).json()
    nom = v["photos"][0]
    infos = attend(atelier, "fait")
    assert infos[nom]["v"] >= v["infos"][nom]["v"]
    assert coin(atelier, nom)[3] == coin(atelier, nom, "mini")[3] == 0
    assert f"originaux/{nom}.webp" in zipfile.ZipFile(io.BytesIO(atelier.get("/api/export").content)).namelist()
    assert atelier.post(f"/api/photos/{nom}/original").status_code == 200
    assert attend(atelier, "original") and coin(atelier, nom)[0] > 200 and coin(atelier, nom)[3] == 255
    atelier.post(f"/api/photos/{nom}/detoure")
    assert attend(atelier, "fait") and coin(atelier, nom)[3] == 0
    atelier.put(f"/api/vins/{vid}/photos", json={"photos": []})
    assert not list((tmp_path / "data/originaux").iterdir())
    assert atelier.post(f"/api/photos/{nom}/detoure").status_code == 404


def test_detourage_rate_garde_la_photo(client):
    vid = client.post("/api/vins", json=VIN).json()["id"]
    nom = envoie(client, vid, jpeg()).json()["photos"][0]
    assert attend(client, "echec")[nom]["erreur"] == "Pas net." and coin(client, nom)[3] == 255


def test_photo_enlevee_pendant_le_detourage(tmp_path):
    s = Stockage(tmp_path)
    vid = s.ajoute({**dict.fromkeys(("appellation", "style", "note_millesime", "detail", "description", "accords"), ""), "debut": None,
                    "premier": False, **VIN})["id"]
    s.ajoute_photo(vid, jpeg())

    def pendant(entree, sortie):
        s.change_photos(vid, [])
        reussit(entree, sortie)

    assert s.detoure_suivante(pendant) and not s.detoure_suivante(pendant)
    assert not list(s.photos.iterdir()) and not list(s.mini.iterdir()) and not list(s.originaux.iterdir())


def test_export_garde_les_originaux(atelier, tmp_path):
    vid = atelier.post("/api/vins", json=VIN).json()["id"]
    nom = envoie(atelier, vid, jpeg()).json()["photos"][0]
    attend(atelier, "fait")
    export = atelier.get("/api/export").content
    with TestClient(cree(tmp_path / "autre", tmp_path, lambda: JOUR, rate), headers={"X-Cave": "1"}) as c2:
        c2.post("/api/import", files={"fichier": ("cave.zip", export)})
        attend(c2, "fait")
        c2.post(f"/api/photos/{nom}/original")
        assert coin(c2, nom)[3] == 255


def _masque(*rectangles):
    m = np.zeros((320, 320), np.float32)
    for h, b, g, d in rectangles:
        m[h:b, g:d] = 1
    return m


def test_contour():
    # Bouteille (goulot et corps), reflet au milieu et tache à côté : une seule forme pleine
    m = _masque((0, 60, 140, 180), (60, 310, 110, 210), (100, 130, 10, 40))
    for y in range(60, 100):  # épaules
        m[y, :110 + (100 - y) * 3 // 4] = m[y, 210 - (100 - y) * 3 // 4:] = 0
    m[150:200, 150:170] = 0
    x = [p[0] * 320 for p in contour(m)]
    assert 109 <= min(x) and max(x) <= 212


@pytest.mark.parametrize("masque", [_masque(), _masque((100, 200, 80, 240)),
                                    _masque((0, 150, 60, 100), (150, 310, 60, 240))])
def test_contour_refuse(masque):
    with pytest.raises(Echec):
        contour(masque)


# ---------- export et import ----------

def test_export_import(client, tmp_path):
    vid = client.post("/api/vins", json=VIN).json()["id"]
    envoie(client, vid, jpeg())
    client.post(f"/api/vins/{vid}/mouvements", json={"delta": -1, "note": "Noël"})
    export = client.get("/api/export").content
    with TestClient(cree(tmp_path / "autre", tmp_path, lambda: JOUR, rate), headers={"X-Cave": "1"}) as c2:
        c2.post("/api/vins", json={**VIN, "nom": "À remplacer"})
        assert c2.post("/api/import", files={"fichier": ("cave.zip", export)}).json() == {"vins": 1}
        assert cave(c2) == cave(client)
        assert [m["note"] for m in c2.get("/api/historique").json()] == ["Noël", ""]
        photo = c2.get("/api/cave").json()["vins"][0]["photos"][0]
        assert c2.get(f"/photos/{photo}").status_code == 200
        assert (tmp_path / "autre/sauvegardes/cave-avant-import.db").is_file()


def fabrique(vins, **fichiers):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("cave.json", json.dumps({"format": 1, "vins": vins}))
        for nom, contenu in fichiers.items():
            z.writestr(f"photos/{nom}.jpg", contenu)
    return f.getvalue()


@pytest.mark.parametrize("mauvais", [
    b"rien", fabrique([{**VIN, "id": "../x"}]), fabrique([{"id": "a"}]), fabrique([{**VIN, "id": "a"}] * 2),
    fabrique([{**VIN, "id": "a", "photos": ["p"]}], p=b"abime")])
def test_import_refuse_sans_rien_perdre(client, mauvais):
    vid = client.post("/api/vins", json=VIN).json()["id"]
    envoie(client, vid, jpeg())
    avant = cave(client)
    assert client.post("/api/import", files={"fichier": ("x.zip", mauvais)}).status_code == 400
    assert cave(client) == avant
    assert client.get(f"/photos/{avant[0]['photos'][0]}").status_code == 200


def test_photos_seules_gardent_l_inventaire(client):
    vid = client.post("/api/vins", json=VIN).json()["id"]
    nom = envoie(client, vid, jpeg()).json()["photos"][0]
    etag = client.get(f"/photos/{nom}").headers["etag"]
    assert client.get(f"/photos/{nom}", headers={"If-None-Match": etag}).status_code == 304
    client.post(f"/api/vins/{vid}/mouvements", json={"delta": -1})
    attend(client, "echec")
    avant = cave(client)
    img, f = io.BytesIO(), io.BytesIO()
    Image.new("RGBA", (900, 1200), (0, 0, 0, 0)).save(img, "WEBP")
    with zipfile.ZipFile(f, "w") as z:
        z.writestr(f"photos/{nom}.webp", img.getvalue())
        z.writestr("photos/inconnue.webp", b"ignoree")
    r = client.post("/api/import", files={"fichier": ("p.zip", f.getvalue())})
    assert r.json() == {"photos": 1} and cave(client) == avant
    rep = client.get(f"/photos/{nom}", headers={"If-None-Match": etag})
    assert rep.status_code == 200 and Image.open(io.BytesIO(rep.content)).getpixel((5, 5))[3] == 0


def test_photos_jpg_de_la_premiere_version(client, tmp_path):
    vid = client.post("/api/vins", json=VIN).json()["id"]
    nom = envoie(client, vid, jpeg()).json()["photos"][0]
    for d in ("photos", "mini"):
        (tmp_path / "data" / d / f"{nom}.webp").unlink()
        (tmp_path / "data" / d / f"{nom}.jpg").write_bytes(jpeg((300, 400)))
    assert client.get(f"/photos/{nom}").headers["content-type"] == "image/jpeg"
    assert f"photos/{nom}.jpg" in zipfile.ZipFile(io.BytesIO(client.get("/api/export").content)).namelist()


# ---------- mise à jour ----------

@pytest.fixture
def maj(tmp_path):
    (tmp_path / "app/deploy").mkdir(parents=True)
    (tmp_path / "app/deploy/start.sh").write_text("ancien")
    (tmp_path / "app/VERSION").write_text("a" * 40)
    (tmp_path / "data").mkdir()
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("cave-manager-bbb/deploy/start.sh", "nouveau")
    rep = {"api": json.dumps({"sha": "b" * 40, "commit": {"message": "Titre\n\nsuite"}}).encode(), "zip": f.getvalue()}
    m = MiseAJour(tmp_path, tmp_path / "data", lambda u: rep["zip" if "codeload" in u else "api"], lambda: m.arrets.append(1))
    m.arrets, m.rep = [], rep
    return m


def test_mise_a_jour_la_nuit(maj, tmp_path):
    maj.nuit(14)
    assert not maj.arrets
    maj.nuit(3)
    assert maj.arrets and (tmp_path / "app/deploy/start.sh").read_text() == "nouveau"
    assert (tmp_path / "app/VERSION").read_text() == "b" * 40 and (tmp_path / "app.prec/VERSION").is_file()
    assert (tmp_path / "essai").read_text() == "0"
    with pytest.raises(ErreurMaj):
        maj.installe()


def test_version_refusee_ou_archive_fausse(maj, tmp_path):
    maj.rep["zip"] = b"faux"
    maj.nuit(3)
    assert (tmp_path / "app/VERSION").read_text() == "a" * 40 and not maj.arrets
    (tmp_path / "refusee").write_text("b" * 40)
    maj.nuit(3)
    assert maj.etat()["refusee"] and not maj.arrets


def test_retour_en_arriere(tmp_path):
    """start.sh remet la version précédente après trois démarrages ratés."""
    script = (RACINE / "deploy/start.sh").read_text().replace("R=/cave", f"R={tmp_path}")
    for d, texte in (("app", script), ("app.prec", "echo ANCIENNE VERSION")):
        (tmp_path / d / "deploy").mkdir(parents=True)
        (tmp_path / d / "deploy/start.sh").write_text(texte)
        (tmp_path / d / "VERSION").write_text(d)
    (tmp_path / "essai").write_text("3")
    r = subprocess.run(["sh", tmp_path / "app/deploy/start.sh"], capture_output=True, text=True)
    assert "ANCIENNE VERSION" in r.stdout
    assert (tmp_path / "refusee").read_text() == "app" and not (tmp_path / "essai").exists()


# ---------- fichiers livrés ----------

def test_compose_et_appellations():
    c = yaml.safe_load((RACINE / "deploy/docker-compose.casaos.yml").read_text())
    commande = c["services"]["cave"]["command"]
    compile(commande[2], "compose", "exec")
    assert "$" not in commande[2]
    ref = json.loads((RACINE / "app/static/appellations.json").read_text())
    assert {a[0] for a in ref["appellations"].values()} <= set(ref["regions"])
    assert all(-6 < a[1] < 19 and 36 < a[2] < 52 for a in ref["appellations"].values())


def test_page(client):
    assert "Ma cave" in client.get("/").text and client.get("/appli.js").status_code == 200
    assert client.get("/sante").json() == {"ok": True}


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js absent")
def test_page_sans_erreur_de_syntaxe():
    code = (RACINE / "app/static/appli.js").read_text()
    r = subprocess.run(["node", "--input-type=module", "--check", "-"], input=code, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ---------- description et plats ----------

@pytest.mark.parametrize("vin,mot", [
    ({}, "gamay"),
    ({"appellation": "Alsace", "type": "blanc", "nom": "Gewurztraminer Cuvée X", "lieu": {**LIEU, "region": "Alsace"}}, "litchi"),
    ({"appellation": "Montagne-Saint-Émilion", "lieu": {**LIEU, "region": "Bordeaux"}}, "merlot"),
    ({"appellation": "Coteaux du Layon Rochefort", "type": "blanc", "style": "liquoreux"}, "Chenin"),
    ({"appellation": "Muscadet", "type": "blanc", "style": "moelleux"}, "doux"),
    ({"appellation": "Champagne", "type": "champagne", "style": "rosé"}, "rosées"),
    ({"appellation": "", "lieu": {**LIEU, "region": "Corse"}}, "corse"),
    ({"appellation": "Vin inconnu", "lieu": {**LIEU, "region": "Autre"}}, "Précise"),
])
def test_conseil(vin, mot):
    c = conseil({**VIN, **vin})
    assert mot in c["description"] and c["accords"]


def test_conseil_appellations_connues():
    connues = json.loads((RACINE / "app/static/appellations.json").read_text())
    noms, regions = set(connues["appellations"]), set(connues["regions"])
    assert not {a for r in conseils.APPELLATIONS for a in r[1].split("|")} - noms
    assert {r[1] for r in conseils.REGIONS} <= regions
    assert conseil({**VIN, "type": "hors-vin"}) == {"description": "", "accords": ""}


def test_textes_de_la_fiche(client):
    v = client.post("/api/vins", json=VIN).json()
    assert v["description"] == "" and "gamay" in v["conseil"]["description"]
    v = client.put(f"/api/vins/{v['id']}", json={**VIN, "description": "Le mien", "accords": "Frites"}).json()
    assert (v["description"], v["accords"]) == ("Le mien", "Frites")
    export = client.get("/api/export").content
    client.delete(f"/api/vins/{v['id']}")
    client.post("/api/import", files={"fichier": ("c.zip", export)})
    assert cave(client)[0]["accords"] == "Frites"


def zip_textes(textes):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("textes.json", json.dumps(textes))
    return {"fichier": ("t.zip", f.getvalue())}


def test_import_de_textes_seuls(client):
    vid = client.post("/api/vins", json={**VIN, "accords": "Les miens"}).json()["id"]
    avant = cave(client)[0]
    textes = {vid: {"description": "Neuve", "accords": "Autres"}, "inconnu": {"description": "x"}}
    assert client.post("/api/import", files=zip_textes(textes)).json() == {"textes": 1}
    assert cave(client)[0] == {**avant, "description": "Neuve"}  # quantité et texte déjà écrit intacts
    assert client.post("/api/import", files=zip_textes(textes)).json() == {"textes": 0}
    for faux in ({"inconnu": {}}, [], {vid: "x"}):
        assert client.post("/api/import", files=zip_textes(faux)).status_code == 400


def test_cave_de_la_version_precedente(tmp_path):
    base = tmp_path / "data" / "cave.db"
    Stockage(base.parent).ajoute({**VIN, "style": "", "note_millesime": "", "debut": None, "premier": False, "detail": "",
                                  "description": "", "accords": ""})
    with sqlite3.connect(base) as bd:
        for c in ("description", "accords"):
            bd.execute(f"ALTER TABLE vins DROP COLUMN {c}")
    v = Stockage(base.parent).vins()[0]
    assert v["quantite"] == 3 and v["description"] == ""
