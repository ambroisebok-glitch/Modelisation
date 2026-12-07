# Besoins en eau des cultures (Streamlit)

Outil pédagogique de modélisation des besoins en eau des cultures et en irrigation, avec comparaison à un scénario climatique futur. Inspiré de CROPWAT, il accompagne le cours court *Crop Water Requirements Modelling under Climate Scenarios* (UNIMA ACEWATER III).

## Fonctionnalités

- ETo par FAO-56 Penman-Monteith (pas de temps mensuel)
- ETc à partir de Kc par stades (initial, développement, mi-saison, fin)
- Pluie efficace (USDA SCS mensuelle)
- Besoins nets et bruts en irrigation selon l'efficacité du système
- Scénario futur par deltas (température en °C, pluie en %)
- Import/export CSV, graphique et tableau détaillé
- Rapport PDF explicatif (données, méthode, résultats commentés, graphiques, tableau mensuel, limites)
- Climat mensuel moyen téléchargé depuis NASA POWER à partir de la position du site
- Position du site : saisie manuelle, GPS du navigateur ou recherche d'un lieu ; l'altitude est récupérée automatiquement (Open-Meteo)

## Lancer en local

```bash
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Déployer sur Streamlit Community Cloud

1. Poussez ce dépôt sur GitHub (public).
2. Allez sur <https://share.streamlit.io>, connectez votre compte GitHub.
3. **Create app** → choisissez le dépôt, la branche `main` et le fichier principal `app.py`.
4. **Deploy**. L'application obtient une adresse du type `https://votre-app.streamlit.app`.

## Position GPS

- **Ma position (GPS)** : cliquez sur l'icône de localisation et autorisez le navigateur. Fonctionne uniquement en HTTPS (Streamlit Cloud) ou sur `localhost`. Sur ordinateur, la précision peut être faible.
- **Rechercher un lieu** : géocodage Open-Meteo, sans clé API.
- L'altitude est lue dans un modèle numérique de terrain (environ 90 m de résolution) à partir des coordonnées, car l'altitude GPS est peu fiable. Elle reste modifiable à la main.
- Si le service est indisponible, la saisie manuelle fonctionne toujours.

## Format du CSV climat

12 lignes (janvier à décembre), première colonne = nom du mois, puis :
`T min (°C)`, `T max (°C)`, `HR (%)`, `Vent (km/j)`, `Insolation (h/j)`, `Pluie (mm)`.
Voir `data/exemple_climat.csv`.

## Hypothèses et limites

- Bilan mensuel simplifié, sans réserve en eau du sol ni calendrier d'irrigation.
- Vent mesuré à 2 m, flux de chaleur du sol nul.
- Les données climatiques par défaut sont des **valeurs d'exemple approximatives**, pas des mesures.
- Le scénario par deltas ne remplace pas des projections CMIP6 corrigées du biais.
- Pour un calendrier détaillé, utiliser CROPWAT ; pour le rendement, AquaCrop.
- À valider en comparant avec CROPWAT sur les mêmes données avant tout usage opérationnel.

## Référence

Allen, R.G., Pereira, L.S., Raes, D., Smith, M. (1998). *Crop evapotranspiration: guidelines for computing crop water requirements.* FAO Irrigation and Drainage Paper 56.

## Licence

MIT (voir `LICENSE`).
