from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from src.config import (
    DATA_PROC,
    DATA_RAW,
    ENCODING,
    HORIZON_PREVISION,
    PART_TEST,
    PROC_FILES,
    RAW_EXTERNAL,
)

# Prophet et cmdstanpy sont bavards a chaque ajustement.
logging.getLogger('prophet').setLevel(logging.ERROR)
logging.getLogger('cmdstanpy').setLevel(logging.ERROR)


def charger_serie() -> pd.DataFrame:
    """Depense mensuelle reelle, jointe a l'indice des prix."""
    budget = pd.read_csv(DATA_RAW / RAW_EXTERNAL['budget'], encoding=ENCODING)
    prix = pd.read_csv(DATA_RAW / RAW_EXTERNAL['inflation'], encoding=ENCODING)

    serie = budget.merge(prix[['mois', 'indice_prix_base_100']], on='mois', how='left')
    serie['ds'] = pd.PeriodIndex(serie['mois'], freq='M').to_timestamp(how='end').normalize()
    serie['y'] = serie['depense_reelle_usd']
    return serie.sort_values('ds').reset_index(drop=True)


def _ajuster(entrainement: pd.DataFrame):
    """Construit et ajuste un Prophet cale sur une serie mensuelle courte."""
    from prophet import Prophet

    modele = Prophet(
        growth='linear',
        yearly_seasonality=False,   # 23 points ne permettent pas de l'identifier
        weekly_seasonality=False,   # serie mensuelle
        daily_seasonality=False,
        seasonality_mode='additive',
        interval_width=0.80,
        changepoint_prior_scale=0.05,
    )
    modele.add_regressor('indice_prix_base_100')
    modele.fit(entrainement[['ds', 'y', 'indice_prix_base_100']])
    return modele


def evaluer(serie: pd.DataFrame) -> dict:
    """La référence naïve reconduit la dernière dépense observée : minimum qu'un
    modèle doit battre pour mériter d'être déployé."""
    n_test = max(int(len(serie) * PART_TEST), 3)
    entrainement = serie.iloc[:-n_test]
    test = serie.iloc[-n_test:]

    modele = _ajuster(entrainement)
    futur = test[['ds', 'indice_prix_base_100']].copy()
    prevision = modele.predict(futur)

    reel = test['y'].to_numpy()
    predit = prevision['yhat'].to_numpy()
    naif = np.full(len(test), entrainement['y'].iloc[-1])

    def mape(observe, attendu):
        return float(np.mean(np.abs((observe - attendu) / observe)) * 100)

    def mae(observe, attendu):
        return float(np.mean(np.abs(observe - attendu)))

    couverture = float(
        np.mean((reel >= prevision['yhat_lower'].to_numpy())
                & (reel <= prevision['yhat_upper'].to_numpy())) * 100
    )

    return {
        'modele': 'Prophet (budget burn)',
        'n_entrainement': len(entrainement),
        'n_test': len(test),
        'mape_%': round(mape(reel, predit), 2),
        'mae_usd': round(mae(reel, predit), 2),
        'mape_naif_%': round(mape(reel, naif), 2),
        'mae_naif_usd': round(mae(reel, naif), 2),
        'gain_sur_naif_%': round((1 - mae(reel, predit) / mae(reel, naif)) * 100, 1),
        'couverture_intervalle_80_%': round(couverture, 1),
    }


def prevoir(serie: pd.DataFrame, horizon: int = HORIZON_PREVISION) -> pd.DataFrame:
    """Ajuste sur toute la serie et projette l'horizon demande."""
    modele = _ajuster(serie)

    dernier = serie['ds'].iloc[-1]
    mois_futurs = pd.period_range(
        pd.Period(dernier, freq='M') + 1, periods=horizon, freq='M'
    ).to_timestamp(how='end').normalize()

    # L'inflation n'est pas connue sur l'horizon : elle est prolongee a plat.
    futur = pd.DataFrame({
        'ds': mois_futurs,
        'indice_prix_base_100': serie['indice_prix_base_100'].iloc[-1],
    })

    passe = serie[['ds', 'indice_prix_base_100']]
    complet = pd.concat([passe, futur], ignore_index=True)
    prevision = modele.predict(complet)

    sortie = prevision[['ds', 'yhat', 'yhat_lower', 'yhat_upper']].copy()
    sortie['mois'] = sortie['ds'].dt.to_period('M').astype(str)
    sortie = sortie.merge(serie[['ds', 'y']], on='ds', how='left')
    sortie['horizon'] = np.where(sortie['y'].isna(), 'prevision', 'observe')
    sortie['indice_prix_projete'] = np.where(
        sortie['horizon'] == 'prevision', 'derniere valeur reconduite', 'observe'
    )

    # Cumul : c'est lui qui repond a la question du bailleur. L'observe est
    # cumule tant qu'il existe, la prevision prend le relais ensuite.
    depense = sortie['y'].where(sortie['y'].notna(), sortie['yhat'])
    sortie['cumul_depense_usd'] = depense.cumsum()
    sortie['cumul_borne_haute_usd'] = (
        sortie['y'].where(sortie['y'].notna(), sortie['yhat_upper']).cumsum()
    )
    sortie['cumul_borne_basse_usd'] = (
        sortie['y'].where(sortie['y'].notna(), sortie['yhat_lower']).cumsum()
    )

    budget_total = pd.read_csv(DATA_RAW / RAW_EXTERNAL['budget'],
                               encoding=ENCODING)['budget_total_projet_usd'].iloc[0]
    sortie['budget_total_usd'] = budget_total
    sortie['taux_execution_projete_%'] = sortie['cumul_depense_usd'] / budget_total * 100.0

    # La periode financee s'arrete au dernier mois du plan de financement. Au-dela,
    # un taux d'execution superieur a 100 % ne signifie pas que le projet a trop
    # depense : il signifie que le rythme actuel deborderait l'enveloppe si le
    # projet continuait. Les deux lectures ne se confondent pas.
    sortie['dans_periode_financee'] = sortie['ds'] <= dernier

    colonnes = ['mois', 'horizon', 'dans_periode_financee', 'y', 'yhat',
                'yhat_lower', 'yhat_upper', 'cumul_depense_usd',
                'cumul_borne_basse_usd', 'cumul_borne_haute_usd',
                'budget_total_usd', 'taux_execution_projete_%', 'indice_prix_projete']
    return sortie[colonnes].rename(columns={'y': 'depense_observee_usd',
                                            'yhat': 'depense_prevue_usd'})


def main() -> dict:
    DATA_PROC.mkdir(parents=True, exist_ok=True)
    serie = charger_serie()

    print(f'Prophet : {len(serie)} points mensuels, de {serie["ds"].iloc[0]:%Y-%m} '
          f'à {serie["ds"].iloc[-1]:%Y-%m}')
    if len(serie) < 24:
        print('  Attention : moins de deux cycles annuels, saisonnalité désactivée.')

    performance = evaluer(serie)
    print(f'  test chronologique sur {performance["n_test"]} mois')
    print(f'  MAPE Prophet {performance["mape_%"]:.2f} %  contre naïf '
          f'{performance["mape_naif_%"]:.2f} %  (gain {performance["gain_sur_naif_%"]:+.1f} %)')
    print(f"  couverture de l'intervalle à 80 % : "
          f'{performance["couverture_intervalle_80_%"]:.1f} %')

    prevision = prevoir(serie)
    prevision.to_csv(DATA_PROC / PROC_FILES['prevision_budget'], index=False, encoding=ENCODING)

    finance = prevision[prevision['dans_periode_financee']].iloc[-1]
    budget_total = finance['budget_total_usd']
    reste = budget_total - finance['cumul_depense_usd']

    print(f'\n  Fin de période financée ({finance["mois"]}) : exécution '
          f'{finance["taux_execution_projete_%"]:.1f} % '
          f'({finance["cumul_depense_usd"]:,.0f} sur {budget_total:,.0f} USD)')
    print(f'  solde non décaissé : {reste:,.0f} USD')

    # Ce que le solde finance encore si le programme se prolonge : question
    # posée à chaque demande d'extension sans coût.
    horizon = prevision[~prevision['dans_periode_financee']]
    if not horizon.empty:
        rythme = horizon['depense_prevue_usd'].mean()
        print(f'  rythme mensuel prévu sur les {len(horizon)} mois suivants : '
              f'{rythme:,.0f} USD')
        print(f'  autonomie du solde à ce rythme : '
              f'{reste / rythme if rythme > 0 else np.inf:.1f} mois')

    return performance


if __name__ == '__main__':
    main()
