# bidder 0.1

Micro-application : importe un fichier BBView (`.bbv`) dans SQLite et l'affiche dans Tabulator.

- Rotations, segments et périodes de service
- Champs importés, noms et ordre des colonnes éditables en YAML sur la page `/fields`
- Bouton pour purger les données
- Aucune donnée n'est incluse dans l'application ni dans l'image : les fichiers `.bbv` sont exclus de git et de l'image Docker

## Publier sur GitHub

    git init -b main
    git add .
    git status        # vérifiez qu'aucun .bbv n'apparaît
    git commit -m "bidder 0.1"
    git remote add origin git@github.com:TON_COMPTE_GITHUB/bidder.git
    git push -u origin main
    git tag v0.1 && git push origin v0.1

La GitHub Action construit l'image et la publie sur GHCR :
- push sur `main` : `ghcr.io/TON_COMPTE_GITHUB/bidder:latest`
- tag `v0.1` : `ghcr.io/TON_COMPTE_GITHUB/bidder:0.1`

Elle refuse de construire si un fichier `.bbv` est suivi par git.

## Déployer

Dans `docker-compose.yml`, remplacez `TON_COMPTE_GITHUB`, puis :

    docker compose pull && docker compose up -d

L'application répond sur le port 8054. Les données (`bidder.db`) et la configuration (`fields.yml`) sont dans `./data`.
Si le dépôt est privé, connectez-vous d'abord : `docker login ghcr.io` (jeton avec la portée `read:packages`).
