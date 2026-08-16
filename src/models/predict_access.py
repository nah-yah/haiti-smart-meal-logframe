from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import (
    CHOCS_CLIMATIQUES, DATA_PROC, DATA_RAW, ENCODING, EXPOSITION_SECURITE,
    PART_TEST, PROC_FILES, RAW_EXTERNAL, SCHOOLS, SEUIL_ALERTE_ACCES,
)

VARIABLES = [
    'incidents_commune',
    'incidents_commune_moy3',
    'routes_bloquees_commune',
    'taux_fermeture_ecole',
    'taux_fermeture_ecole_moy3',
    'exposition',
    'eleves_inscrits',
    'choc_climat_cible',
    'inflation',
    'mois_cible_calendaire',
]


def _choc_par_departement_mois() -> pd.DataFrame:
    lignes = []
    for choc in CHOCS_CLIMATIQUES:
        depart = pd.Period(choc['mois'], freq='M')
        for decalage, remanence in enumerate(choc['remanence']):
            for departement, part in choc['departements'].items():
                lignes.append({
                    'mois_cible': str(depart + decalage),
                    'departement': departement,
                    'choc_climat_cible': remanence * part,
                })
    return pd.DataFrame(lignes)


def construire_jeu() -> pd.DataFrame:
    """Panel école-mois, cible au mois suivant.

    La maille est celle à laquelle la logistique planifie. Une première version
    prédisait jour par jour et échouait : dans une école un mois donné, rien ne
    distingue le mardi du jeudi, le bruit irréductible domine. 422 fausses
    alertes pour 24 fermetures détectées."""
    repas = pd.read_csv(DATA_PROC / PROC_FILES['repas'], encoding=ENCODING)
    repas = repas.dropna(subset=['repas_servis']).copy()
    repas['ferme'] = (repas['repas_servis'] == 0).astype(int)

    panel = (repas.groupby(['ecole_id', 'mois'], as_index=False)
                  .agg(jours_service=('ferme', 'size'),
                       jours_fermes=('ferme', 'sum')))
    panel['taux_fermeture_ecole'] = panel['jours_fermes'] / panel['jours_service'] * 100.0

    ecoles = pd.DataFrame(list(SCHOOLS))
    ecoles['exposition'] = ecoles['exposition_securite'].map(EXPOSITION_SECURITE)
    panel = panel.merge(
        ecoles[['ecole_id', 'commune', 'departement', 'eleves_inscrits', 'exposition']],
        on='ecole_id', how='left',
    )

    # Incidents de la commune, au mois courant et en moyenne sur trois mois.
    securite = pd.read_csv(DATA_RAW / RAW_EXTERNAL['securite'], encoding=ENCODING)
    correspondance = {e['commune'].upper(): e['commune'] for e in SCHOOLS}
    securite['commune'] = securite['commune'].map(correspondance)
    securite = securite.dropna(subset=['commune']).sort_values(['commune', 'mois'])
    securite['incidents_commune_moy3'] = (
        securite.groupby('commune')['nb_incidents']
                .transform(lambda s: s.rolling(3, min_periods=1).mean())
    )
    panel = panel.merge(
        securite[['mois', 'commune', 'nb_incidents', 'nb_routes_bloquees', 'incidents_commune_moy3']]
            .rename(columns={'nb_incidents': 'incidents_commune',
                             'nb_routes_bloquees': 'routes_bloquees_commune'}),
        on=['mois', 'commune'], how='left',
    )

    prix = pd.read_csv(DATA_RAW / RAW_EXTERNAL['inflation'], encoding=ENCODING)
    panel = panel.merge(
        prix[['mois', 'inflation_glissement_annuel_%']].rename(
            columns={'inflation_glissement_annuel_%': 'inflation'}),
        on='mois', how='left',
    )

    panel = panel.sort_values(['ecole_id', 'mois']).reset_index(drop=True)
    panel['taux_fermeture_ecole_moy3'] = (
        panel.groupby('ecole_id')['taux_fermeture_ecole']
             .transform(lambda s: s.rolling(3, min_periods=1).mean())
    )

    # --- Cible : le mois scolaire suivant -----------------------------------
    # Le decalage se fait sur le mois scolaire suivant effectivement observe, et
    # non sur le mois calendaire : juillet et aout n'existent pas dans la serie.
    for colonne, nouveau in (('mois', 'mois_cible'),
                             ('jours_fermes', 'jours_fermes_cible'),
                             ('jours_service', 'jours_service_cible')):
        panel[nouveau] = panel.groupby('ecole_id')[colonne].shift(-1)

    panel = panel.dropna(subset=['mois_cible']).copy()
    panel['interruption_cible'] = (panel['jours_fermes_cible'] > 0).astype(int)
    panel['mois_cible_calendaire'] = pd.PeriodIndex(panel['mois_cible'], freq='M').month

    panel = panel.merge(_choc_par_departement_mois(), on=['mois_cible', 'departement'], how='left')
    panel['choc_climat_cible'] = panel['choc_climat_cible'].fillna(0.0)

    return panel.dropna(subset=VARIABLES).reset_index(drop=True)


def decouper(panel: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Decoupage chronologique sur le mois d'observation."""
    mois = sorted(panel['mois'].unique())
    coupe = mois[int(len(mois) * (1 - PART_TEST))]
    return panel[panel['mois'] < coupe].copy(), panel[panel['mois'] >= coupe].copy()


def entrainer(entrainement: pd.DataFrame):
    """Classifieur volontairement peu profond : le panel compte peu de lignes."""
    from xgboost import XGBClassifier

    modele = XGBClassifier(
        n_estimators=180,
        max_depth=3,
        learning_rate=0.05,
        subsample=0.9,
        colsample_bytree=0.9,
        min_child_weight=4,
        reg_lambda=2.0,
        eval_metric='logloss',
        random_state=42,
        n_jobs=2,
    )
    modele.fit(entrainement[VARIABLES], entrainement['interruption_cible'])
    return modele


def entrainer_volume(entrainement: pd.DataFrame):
    """Regression du nombre de journees perdues, pour dimensionner la reponse."""
    from xgboost import XGBRegressor

    modele = XGBRegressor(
        n_estimators=180,
        max_depth=3,
        learning_rate=0.05,
        subsample=0.9,
        colsample_bytree=0.9,
        min_child_weight=4,
        reg_lambda=2.0,
        objective='count:poisson',  # une duree en journees est un comptage
        random_state=42,
        n_jobs=2,
    )
    modele.fit(entrainement[VARIABLES], entrainement['jours_fermes_cible'])
    return modele


def evaluer(modele, modele_volume, entrainement: pd.DataFrame, test: pd.DataFrame) -> dict:
    """Metriques de classification, comparees a deux references naives."""
    from sklearn.metrics import (
        accuracy_score, average_precision_score, confusion_matrix,
        f1_score, mean_absolute_error, precision_score, recall_score, roc_auc_score,
    )

    reel = test['interruption_cible'].to_numpy()
    proba = modele.predict_proba(test[VARIABLES])[:, 1]
    predit = (proba >= SEUIL_ALERTE_ACCES).astype(int)
    tn, fp, fn, tp = confusion_matrix(reel, predit, labels=[0, 1]).ravel()

    # Reference 1 : annoncer toujours la classe majoritaire de l'entrainement.
    majoritaire = int(entrainement['interruption_cible'].mode().iloc[0])
    acc_majoritaire = accuracy_score(reel, np.full(len(reel), majoritaire))

    # Reference 2 : la propension historique propre a chaque ecole, qui est ce
    # qu'un coordinateur experimente utilise deja de tete.
    propension = entrainement.groupby('ecole_id')['interruption_cible'].mean()
    base = test['ecole_id'].map(propension).fillna(entrainement['interruption_cible'].mean())
    auc_propension = roc_auc_score(reel, base) if len(set(reel)) > 1 else np.nan

    volume_predit = modele_volume.predict(test[VARIABLES])
    volume_naif = np.full(len(test), entrainement['jours_fermes_cible'].mean())

    return {
        'modele': 'XGBoost (interruption ecole-mois)',
        'n_entrainement': len(entrainement),
        'n_test': len(test),
        'prevalence_%': round(reel.mean() * 100, 1),
        'roc_auc': round(roc_auc_score(reel, proba), 3) if len(set(reel)) > 1 else np.nan,
        'roc_auc_propension_ecole': round(auc_propension, 3),
        'pr_auc': round(average_precision_score(reel, proba), 3),
        'exactitude': round(accuracy_score(reel, predit), 3),
        'exactitude_majoritaire': round(acc_majoritaire, 3),
        'precision': round(precision_score(reel, predit, zero_division=0), 3),
        'rappel': round(recall_score(reel, predit, zero_division=0), 3),
        'f1': round(f1_score(reel, predit, zero_division=0), 3),
        'vrais_positifs': int(tp),
        'faux_positifs': int(fp),
        'faux_negatifs': int(fn),
        'vrais_negatifs': int(tn),
        'mae_journees_perdues': round(mean_absolute_error(test['jours_fermes_cible'], volume_predit), 2),
        'mae_journees_naif': round(mean_absolute_error(test['jours_fermes_cible'], volume_naif), 2),
        'seuil_alerte': SEUIL_ALERTE_ACCES,
    }


def importance_variables(modele) -> pd.DataFrame:
    """Contribution de chaque variable, en part du gain total."""
    gains = modele.get_booster().get_score(importance_type='gain')
    table = pd.DataFrame({'variable': list(gains.keys()), 'gain': list(gains.values())})
    table['part_%'] = (table['gain'] / table['gain'].sum() * 100).round(1)
    return table.sort_values('part_%', ascending=False).reset_index(drop=True)


def main() -> dict:
    DATA_PROC.mkdir(parents=True, exist_ok=True)

    panel = construire_jeu()
    entrainement, test = decouper(panel)

    print(f'XGBoost : panel de {len(panel)} lignes école-mois '
          f'({panel["ecole_id"].nunique()} écoles)')
    print(f'  entraînement {entrainement["mois"].min()} à {entrainement["mois"].max()} '
          f'({len(entrainement)} obs, {entrainement["interruption_cible"].mean() * 100:.1f} % '
          f'avec interruption)')
    print(f'  test         {test["mois"].min()} à {test["mois"].max()} '
          f'({len(test)} obs, {test["interruption_cible"].mean() * 100:.1f} % avec interruption)')

    modele = entrainer(entrainement)
    modele_volume = entrainer_volume(entrainement)
    performance = evaluer(modele, modele_volume, entrainement, test)

    print(f'\n  ROC-AUC {performance["roc_auc"]:.3f}  contre '
          f'{performance["roc_auc_propension_ecole"]:.3f} pour la propension historique')
    print(f'  exactitude {performance["exactitude"]:.3f} contre '
          f'{performance["exactitude_majoritaire"]:.3f} pour la classe majoritaire')
    print(f'  au seuil {SEUIL_ALERTE_ACCES:.2f} : précision {performance["precision"]:.3f}, '
          f'rappel {performance["rappel"]:.3f}, F1 {performance["f1"]:.3f}')
    print(f'  {performance["vrais_positifs"]} interruptions détectées, '
          f'{performance["faux_negatifs"]} manquées, '
          f'{performance["faux_positifs"]} fausses alertes')
    print(f'  journées perdues : MAE {performance["mae_journees_perdues"]:.2f} contre '
          f'{performance["mae_journees_naif"]:.2f} pour la moyenne')

    print('\n  Variables les plus contributives :')
    for _, ligne in importance_variables(modele).head(5).iterrows():
        print(f'    {ligne["variable"]:<28} {ligne["part_%"]:>5.1f} %')

    # --- Sortie operationnelle ----------------------------------------------
    panel['proba_interruption'] = modele.predict_proba(panel[VARIABLES])[:, 1]
    panel['journees_perdues_attendues'] = modele_volume.predict(panel[VARIABLES]).round(1)
    panel['echantillon'] = np.where(panel['mois'] < test['mois'].min(), 'entrainement', 'test')
    panel['alerte'] = panel['proba_interruption'] >= SEUIL_ALERTE_ACCES

    colonnes = ['mois', 'mois_cible', 'ecole_id', 'commune', 'departement', 'echantillon',
                'proba_interruption', 'journees_perdues_attendues', 'alerte',
                'jours_fermes_cible', 'jours_service_cible', 'interruption_cible',
                'incidents_commune', 'choc_climat_cible', 'exposition']
    sortie = panel[colonnes].sort_values(['mois_cible', 'proba_interruption'],
                                         ascending=[True, False])
    sortie.to_csv(DATA_PROC / PROC_FILES['risque_acces'], index=False, encoding=ENCODING)

    dernier = sortie[sortie['mois_cible'] == sortie['mois_cible'].max()]
    print(f'\n  Écoles à surveiller pour {dernier["mois_cible"].iloc[0]} :')
    for _, ligne in dernier.head(5).iterrows():
        print(f'    {ligne["ecole_id"]}  {ligne["commune"]:<20} '
              f'risque {ligne["proba_interruption"]:.2f}  '
              f'{ligne["journees_perdues_attendues"]:.1f} journée(s) attendue(s)  '
              f'(observé : {ligne["jours_fermes_cible"]:.0f})')

    return performance


if __name__ == '__main__':
    main()
