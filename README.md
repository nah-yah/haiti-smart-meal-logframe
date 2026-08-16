# Smart Logframe : MEAL Predictif en Haiti
--- 

## Contexte
Les programmes ONG en Haiti (cantines scolaires) subissent des chocs systemiques violents (inflation du Gourde, insecurite gangsteriste). Le suivi MEAL traditionnel sur Excel est reactif, lent et aveugle a ces variables exogenes.

## Objectif
Automatiser le calcul des indicateurs du Logframe via Python/SQL et integrer les risques macro-economiques comme variables predictives pour le pilotage operationnel.

## Architecture
```
KoboToolbox / BRH API -> ETL (Pandas/SQL) -> Predictive Models (Scikit-learn/Prophet) -> Dashboard (Streamlit)
```

## 1. Logframe (Cantines Scolaires)

| Niveau | Narratif | Indicateur (OVI) | Cible | Source Verification (MoV) |
| :--- | :--- | :--- | :--- | :--- |
| IMPACT | Resilience alimentaire | % menages IPC Phase 3+ | < 15% | Cartes IPC (Secondaire) |
| EFFET 1 | Retention scolaire | Taux de retention | >= 85% | Registres scolaires (Primaire) |
| EFFET 2 | Alimentation menages | Score Consommation Alimentaire (FCS) | >= 42 (75% menages) | Enquetes Kobo (Primaire) |
| EFFET 3 | Revenus agriculteurs | Croissance revenu cooperatives | + 20% | Suivi ventes (Primaire) |
| EXTRANT 1 | Repas nutritifs servis | # Repas journaliers servis | 5 000 / jour | Rapports cuisinieres (Primaire) |
| EXTRANT 2 | Achats locaux effectues | Ratio Achat Local / Import | >= 70% | BDD Procurement (Primaire) |

## 2. Risques & Modelisation (Pont MEAL-Data Science)

| Risque (Variable exogene) | Impact sur Logframe | Modele Data Science |
| :--- | :--- | :--- |
| Insecurite (Zones Rouges) | Bloque EXTRANT 1 (Livraison), chute EFFET 1 | Classification : Prediction accessibilite routes |
| Inflation (Taux USD/Gourde) | Detruit EXTRANT 2 (Pouvoir d'achat budget) | Time Series (Prophet) : Prediction Budget Burn |
| Choc Climatique (Cyclones) | Perturbe EXTRANT 2 (Penurie locale) | Optimisation Lineaire (PuLP) : Recalcul approvisionnement |

## Stack
- Code : Python (Pandas, Scikit-learn, Prophet, PuLP)
- BDD : SQLite / PostgreSQL
- Viz : Streamlit, Plotly

## Execution

Le tableau de bord ne lit que les sorties du pipeline : il faut donc lancer
celui-ci une premiere fois, sans quoi l'application affiche son ecran d'attente.

```bash
pip install -r requirements.txt

python main.py                     # pipeline complet, Phases 2 a 4
python main.py --skip-simulation   # repart des CSV bruts deja presents
python main.py --skip-models       # s'arrete apres les indicateurs

streamlit run src/app/smart_logframe_app.py
```

La simulation est semee (`config.RANDOM_SEED`), donc rejouer le pipeline entier
reproduit exactement les memes fichiers.

## Conteneur

```bash
docker compose run --rm pipeline    # genere les donnees dans le volume partage
docker compose up dashboard         # sert le tableau de bord sur le port 8501
```

Les donnees ne sont pas copiees dans l'image : `data/` est ignore et la
simulation etant semee, le conteneur regenere lui-meme un jeu identique. Le
volume `donnees` relie les deux services, le pipeline y ecrit et le tableau de
bord y lit.

## Donnees reelles

Le cadre macroeconomique et securitaire n'est pas simule. Il provient de la BRH,
de l'IHSI, du BINUH et de l'IPC, et est versionne dans
`src/data_simulation/reference/`, dont le README documente chaque source et
distingue les valeurs publiees des valeurs reconstituees. Seules les
observations programmatiques, menage par menage et ecole par ecole, sont
simulees.