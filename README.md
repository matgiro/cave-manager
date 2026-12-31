# Cave manager

Inventaire de cave à vin auto-hébergé, prévu pour CasaOS : carte des vins, tri par année, urgence, type
ou région, photos des bouteilles (fond transparent accepté), ajouts et retraits en un geste, journal des bouteilles ouvertes.

Le fond des nouvelles photos est retiré sur le serveur, en arrière-plan. L'original est gardé et se remet d'un
bouton. L'outil ([silueta, dérivé de U²-Net](https://github.com/xuebinqin/U-2-Net), 44 Mo) est téléchargé à la première
photo ; chaque détourage utilise environ 600 Mo de mémoire pendant quelques secondes.

**L'inventaire et les photos restent sur le serveur** (`/DATA/AppData/cave-manager/data`). Ce dépôt ne
contient que le code.

## Installer sur CasaOS

1. CasaOS → **App Store** → **+** → **Installer une appli personnalisée** → **Importer** → colle le contenu de
   [`deploy/docker-compose.casaos.yml`](deploy/docker-compose.casaos.yml) → **Installer**.
2. Attends une à deux minutes au premier démarrage, puis ouvre `http://<IP du CasaOS>:8473`.
3. **⚙ → Importer une cave** si tu as un fichier `cave.zip`, sinon **+ Ajouter**.

## Appli Android

Télécharge [Cave.apk](https://github.com/matgiro/cave-manager/releases/download/apk/Cave.apk) sur le téléphone et
installe-la. Au premier lancement, indique l'adresse du CasaOS et, pour l'extérieur, celle de Tailscale : si
l'une ne répond pas, l'appli essaie l'autre. Android 10 ou plus récent.

## Mises à jour et sauvegardes

- Entre 3 h et 5 h, le serveur installe la dernière version de la branche `main` (réglable dans ⚙). Si elle ne
  démarre pas, la précédente est remise.
- L'inventaire est copié chaque jour dans `data/sauvegardes` (14 jours gardés). **⚙ → Exporter** donne un fichier
  complet, photos comprises.

## À savoir

- Il n'y a pas de mot de passe : toute personne sur le réseau de la maison ou sur le Tailscale peut modifier la
  cave. Ne pas exposer le port 8473 sur Internet.
- La clé de signature Android est dans le dépôt, pour que chaque version s'installe par-dessus la précédente.
  N'installer Cave.apk que depuis ce dépôt.
- L'urgence vient des années « à boire » de chaque fiche. À partir de septembre, un vin à finir dans l'année
  passe en « Tout de suite ».

## Développement

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest httpx pyyaml
.venv/bin/python -m pytest -q
CAVE_DATA=data .venv/bin/uvicorn app.main:cree --factory --reload
```

| Fichier | Rôle |
| --- | --- |
| `app/regles.py` | urgence et texte « à boire » |
| `app/stockage.py` | SQLite, photos, export et import |
| `app/conseils.py` | Description et plats proposés selon l'appellation, tant que la fiche n'a pas les siens |
| `app/detourage.py` | retrait du fond des photos |
| `app/maj.py`, `deploy/start.sh` | mise à jour et retour en arrière |
| `app/static/` | page web, fond de carte, appellations |
| `android/` | appli Android (WebView) |
