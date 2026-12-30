"""Détourage des bouteilles sur le serveur : l'image n'est jamais envoyée ailleurs.

Le modèle « silueta » (44 Mo, variante réduite de U²-Net) est téléchargé une seule fois. Son masque
est ensuite redressé en forme de bouteille : plus grande forme, puis un bord gauche et un bord droit
par ligne, lissés, ce qui rebouche les reflets et le verre sombre."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/silueta.onnx"
SHA256 = "75da6c8d2f8096ec743d071951be73b4a8bc7b3e51d9a6625d63644f90ffeedb"
COTE = 320


class Echec(Exception):
    """Pas de bouteille nette : la photo d'origine reste en place."""


def _telecharge(cible: Path) -> None:
    tmp = cible.with_suffix(f".{os.getpid()}.tmp")
    try:
        with urllib.request.urlopen(URL, timeout=60) as rep, open(tmp, "wb") as f:
            somme = hashlib.sha256()
            while bloc := rep.read(1 << 20):
                somme.update(bloc)
                f.write(bloc)
        if somme.hexdigest() != SHA256:
            raise OSError("modèle de détourage inattendu")
        tmp.replace(cible)
    finally:
        tmp.unlink(missing_ok=True)


def _mediane(np, x, n):
    bords = np.pad(x, n // 2, mode="edge")
    return np.median(np.lib.stride_tricks.sliding_window_view(bords, n), axis=1)


def _plus_grande_forme(np, masque):
    """Relie les segments qui se touchent d'une ligne à l'autre et garde le plus grand ensemble."""
    segments, parent, dessus = [], [], []

    def racine(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for y, ligne in enumerate(masque):
        bords = np.flatnonzero(np.diff(np.concatenate(([0], ligne.astype(np.int8), [0])))).tolist()
        ici = []
        for a, b in zip(bords[::2], bords[1::2]):
            n = len(segments)
            segments.append((y, a, b))
            parent.append(n)
            for m in dessus:
                if segments[m][1] < b and segments[m][2] > a:
                    parent[racine(m)] = racine(n)
            ici.append(n)
        dessus = ici
    tailles: dict[int, int] = {}
    for n, (_, a, b) in enumerate(segments):
        tailles[racine(n)] = tailles.get(racine(n), 0) + b - a
    forme = np.zeros_like(masque)
    if tailles:
        gagnant = max(tailles, key=tailles.get)
        for n, (y, a, b) in enumerate(segments):
            if racine(n) == gagnant:
                forme[y, a:b] = True
    return forme


def contour(proba) -> list[tuple[float, float]]:
    """Contour de la bouteille (0 à 1) dans le masque du modèle, ou Echec."""
    import numpy as np

    h, l = proba.shape
    meilleur = _plus_grande_forme(np, proba > 0.5)
    taille = meilleur.sum()
    if taille < 0.04 * h * l:
        raise Echec("Aucune bouteille nette sur la photo.")
    lignes = np.flatnonzero(meilleur.any(axis=1))
    haut, bas = lignes[0], lignes[-1]
    y = np.arange(haut, bas + 1)
    gauche = np.interp(y, lignes, meilleur[lignes].argmax(axis=1))
    droite = np.interp(y, lignes, l - 1 - meilleur[lignes][:, ::-1].argmax(axis=1))
    gauche, droite = _mediane(np, gauche, 11), _mediane(np, droite, 11)
    noyau = np.hanning(15)[1:-1] / np.hanning(15).sum()
    gauche = np.convolve(np.pad(gauche, 6, mode="edge"), noyau, "valid") + 0.6
    droite = np.convolve(np.pad(droite, 6, mode="edge"), noyau, "valid") - 0.2
    # Un contour qui saute d'un coup, ailleurs qu'au goulot et au fond, est une découpe ratée
    corps = slice(len(y) // 12, len(y) * 9 // 10)
    for bord in (gauche[corps], droite[corps]):
        if len(bord) > 6 and np.abs(bord[6:] - bord[:-6]).max() > 0.17 * np.median(droite - gauche):
            raise Echec("Le contour de la bouteille n'est pas net.")
    # Une étiquette seule, dont le verre a été pris pour le fond, est plus courte qu'une bouteille
    largeur = np.median(droite - gauche) / l * 3
    if haut > 0.08 * h and (bas - haut) / h * 4 < 2 * largeur:
        raise Echec("Le verre se confond avec le fond de la photo.")
    pts = [(g / l, i / h) for g, i in zip(gauche, y)] + [((d + 1) / l, i / h) for d, i in zip(droite[::-1], y[::-1])]
    return pts


class Detoureur:
    def __init__(self, modele: Path):
        self.modele = Path(modele)

    def proba(self, img: Image.Image):
        import numpy as np
        import onnxruntime as ort

        if not self.modele.is_file():
            self.modele.parent.mkdir(parents=True, exist_ok=True)
            _telecharge(self.modele)
        x = np.asarray(img.convert("RGB").resize((COTE, COTE), Image.LANCZOS), np.float32)
        if np.median(x) < 75:  # photo prise dans une cave sombre
            x = 255 * (x / 255) ** 0.5
        x = (x / max(x.max(), 1) - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
        opt = ort.SessionOptions()
        opt.enable_cpu_mem_arena = False
        opt.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
        session = ort.InferenceSession(str(self.modele), opt, providers=["CPUExecutionProvider"])
        r = session.run(None, {session.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
        return (r - r.min()) / max(float(r.max() - r.min()), 1e-6)

    def __call__(self, img: Image.Image) -> Image.Image:
        """Bouteille seule, centrée sur un fond transparent au format 3:4."""
        pts = contour(self.proba(img))
        l, h = img.size
        fin = Image.new("L", (l * 2, h * 2))
        ImageDraw.Draw(fin).polygon([(x * l * 2, y * h * 2) for x, y in pts], fill=255)
        sortie = img.convert("RGB").convert("RGBA")
        sortie.putalpha(fin.resize((l, h), Image.LANCZOS))
        sortie = sortie.crop(sortie.getchannel("A").getbbox())
        haut = min(y for _, y in pts) * h
        marge = 0 if haut < 0.02 * h else round(sortie.height * 0.04)  # goulot hors cadre : collé en haut
        H = sortie.height + marge + round(sortie.height * 0.04)
        L = max(round(H * 3 / 4), round(sortie.width * 1.1))
        H = max(H, round(L * 4 / 3))
        fond = Image.new("RGBA", (L, H), (0, 0, 0, 0))
        fond.paste(sortie, ((L - sortie.width) // 2, marge if not marge else (H - sortie.height) // 2))
        fond.thumbnail((1200, 1600), Image.LANCZOS)
        return fond


def dans_un_autre_processus(modele: Path, entree: Path, sortie: Path) -> None:
    """La mémoire (600 Mo environ) est rendue aussitôt, et un plantage du calcul n'arrête pas la cave."""
    try:
        r = subprocess.run([sys.executable, "-m", "app.detourage", str(Path(modele).resolve()),
                            str(entree.resolve()), str(sortie.resolve())],
                           cwd=Path(__file__).parent.parent, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        raise Echec("Le serveur a mis trop de temps.") from None
    if r.returncode == 3:
        raise Echec(r.stdout.strip())
    if r.returncode or not sortie.is_file():
        raise RuntimeError(f"détourage arrêté (code {r.returncode}) : {r.stderr[-500:]}")


def _main() -> int:
    modele, entree, sortie = map(Path, sys.argv[1:4])
    try:
        with Image.open(entree) as img:
            Detoureur(modele)(img).save(sortie, "WEBP", quality=88)
    except Echec as exc:
        print(exc)
        return 3
    except OSError as exc:
        print(f"L'outil de détourage n'a pas pu être téléchargé ({exc})." if not modele.is_file() else exc)
        return 3
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(_main())
