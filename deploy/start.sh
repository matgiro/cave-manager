#!/bin/sh
# Démarrage dans CasaOS. Le code est dans /cave/app, les données dans /cave/data.
set -e
R=/cave

# Une mise à jour vient d'être installée : après 3 démarrages ratés, on remet la version précédente
if [ -f "$R/essai" ]; then
  N=$(cat "$R/essai")
  if [ "$N" -ge 3 ] && [ -d "$R/app.prec" ]; then
    echo "La nouvelle version ne démarre pas : retour à la précédente"
    cp "$R/app/VERSION" "$R/refusee" 2>/dev/null || true
    rm -rf "$R/app.echec" "$R/essai"
    mv "$R/app" "$R/app.echec"
    mv "$R/app.prec" "$R/app"
    exec sh "$R/app/deploy/start.sh"
  fi
  echo $((N + 1)) > "$R/essai"
fi

cd "$R/app"
if [ ! -x "$R/venv/bin/uvicorn" ] || ! cmp -s requirements.txt "$R/venv/requirements.txt"; then
  echo "Installation des bibliothèques Python (une minute environ)"
  python -m venv --clear "$R/venv"
  "$R/venv/bin/pip" install -q --no-cache-dir --disable-pip-version-check -r requirements.txt
  cp requirements.txt "$R/venv/requirements.txt"
fi

echo "Cave prête sur le port 8473"
exec "$R/venv/bin/uvicorn" app.main:cree --factory --host 0.0.0.0 --port 8000 --no-access-log
