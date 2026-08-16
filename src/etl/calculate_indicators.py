from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import (
    CARI_INSECURITE, DATA_PROC, DATA_RAW, ENCODING, FCS_BORDERLINE_MAX,
    FCS_POOR_MAX, FCS_WEIGHTS, FES_SEUILS, LCS_SCORES, LCS_STRATEGIES,
    LOWER_IS_BETTER, PROC_FILES, RAW_EXTERNAL, RCSI_SEUIL_STRESS, RCSI_WEIGHTS,
    SCHOOLS, TARGETS, THRESHOLDS,
)

# Metadonnees du Logframe : rattachement de chaque OVI a son niveau narratif.
LOGFRAME_META = {
    'CARI_INSEC': {
        'niveau': 'IMPACT',
        'narratif': 'Résilience alimentaire améliorée',
        'indicateur': '% ménages bénéficiaires en insécurité alimentaire (CARI 3-4)',
        'unite': '%',
        'source': 'Enquêtes ménages Kobo, console CARI du PAM (primaire)',
    },
    'RETENTION': {
        'niveau': 'EFFET 1',
        'narratif': 'Rétention scolaire améliorée',
        'indicateur': 'Taux de fréquentation scolaire',
        'unite': '%',
        'source': 'Registres scolaires (primaire)',
    },
    'FCS_COVERAGE': {
        'niveau': 'EFFET 2',
        'narratif': 'Alimentation adéquate des ménages',
        'indicateur': f'% ménages avec FCS >= {TARGETS["FCS"]:.0f}',
        'unite': '%',
        'source': 'Enquêtes ménages Kobo (primaire)',
    },
    'COOP_GROWTH': {
        'niveau': 'EFFET 3',
        'narratif': 'Revenus des agriculteurs augmentés',
        'indicateur': 'Croissance réelle du revenu des coopératives',
        'unite': '%',
        'source': 'Suivi des ventes coopératives (primaire)',
    },
    'MEALS': {
        'niveau': 'EXTRANT 1',
        'narratif': 'Repas nutritifs servis',
        'indicateur': 'Repas servis par jour de classe',
        'unite': 'repas/jour',
        'source': 'Fiches cuisinières (primaire)',
    },
    'LOCAL_RATIO': {
        'niveau': 'EXTRANT 2',
        'narratif': 'Achats locaux effectués',
        'indicateur': 'Ratio achat local / total',
        'unite': '%',
        'source': 'Base procurement (primaire)',
    },
    'BUDGET_EXEC': {
        'niveau': 'ACTIVITÉS',
        'narratif': 'Mise en oeuvre et logistique',
        'indicateur': "Taux d'exécution budgétaire cumulé",
        'unite': '%',
        'source': 'Base finance (primaire)',
    },
}

ORDRE_NIVEAUX = ('IMPACT', 'EFFET 1', 'EFFET 2', 'EFFET 3', 'EXTRANT 1', 'EXTRANT 2', 'ACTIVITÉS')

# Mois-cible du jalon d'execution budgetaire, tel que fixe dans le Logframe.
BUDGET_JALON_MOIS = 9

# Indicateurs dont la cible est un volume et non un taux : leur cible se
# repartit au prorata quand on descend sous le perimetre du programme.
CIBLES_EN_VOLUME = frozenset({'MEALS'})


PROGRAMME = 'Programme'


def _lire_proc(cle: str) -> pd.DataFrame:
    return pd.read_csv(DATA_PROC / PROC_FILES[cle], encoding=ENCODING)


def _lire_raw(cle: str) -> pd.DataFrame:
    return pd.read_csv(DATA_RAW / RAW_EXTERNAL[cle], encoding=ENCODING)


def _departement_par_ecole() -> dict:
    return {e['ecole_id']: e['departement'] for e in SCHOOLS}


def ventiler(df: pd.DataFrame, calcul) -> pd.DataFrame:
    """Le calcul est rejoué sur chaque sous-ensemble, jamais dérivé de
    l'agrégat : sinon un département de quatre écoles pèserait autant qu'un de
    cinq. Une source centralisée ne produit que la ligne Programme."""
    blocs = [calcul(df).assign(perimetre=PROGRAMME)]
    if 'departement' in df.columns:
        for departement in sorted(df['departement'].dropna().unique()):
            bloc = calcul(df[df['departement'] == departement])
            if not bloc.empty:
                blocs.append(bloc.assign(perimetre=departement))
    return pd.concat(blocs, ignore_index=True)


def contexte_macro() -> pd.DataFrame:
    fx = _lire_raw('change')
    fx['date'] = pd.to_datetime(fx['date'])
    fx['mois'] = fx['date'].dt.to_period('M').astype(str)

    mensuel = (fx.groupby('mois', as_index=False)
                 .agg(taux_change_moyen=('taux_reference_usd_htg', 'mean'),
                      taux_change_fin_mois=('taux_reference_usd_htg', 'last'))
                 .sort_values('mois'))
    mensuel['variation_change_%'] = (
        mensuel['taux_change_moyen'] / mensuel['taux_change_moyen'].iloc[0] - 1.0
    ) * 100.0

    prix = _lire_raw('inflation')[['mois', 'inflation_glissement_annuel_%', 'indice_prix_base_100']]
    macro = mensuel.merge(prix, on='mois', how='left')
    macro['indice_prix'] = macro['indice_prix_base_100'] / macro['indice_prix_base_100'].iloc[0]
    return macro


def calculer_rcsi(menages: pd.DataFrame) -> pd.Series:
    colonnes = [f'rcsi_{s}' for s in RCSI_WEIGHTS]
    poids = np.array([RCSI_WEIGHTS[s] for s in RCSI_WEIGHTS])
    jours = menages[colonnes]
    complet = jours.notna().all(axis=1)
    score = jours.to_numpy(dtype=float) @ poids
    return pd.Series(np.where(complet, score, np.nan), index=menages.index)


def classer_lcs(menages: pd.DataFrame) -> pd.Series:
    """La gravité prime sur le nombre : un ménage ayant vendu sa terre est classé
    en urgence même s'il n'a coché qu'une case."""
    classe = pd.Series('aucune', index=menages.index, dtype='object')
    renseigne = pd.Series(False, index=menages.index)

    for gravite in ('stress', 'crise', 'urgence'):
        colonnes = [f'lcs_{s}' for s in LCS_STRATEGIES[gravite] if f'lcs_{s}' in menages.columns]
        if not colonnes:
            continue
        bloc = menages[colonnes]
        renseigne |= bloc.notna().any(axis=1)
        classe = classe.mask(bloc.fillna(False).any(axis=1), gravite)

    return classe.where(renseigne)


def score_fes(part_alimentaire: pd.Series) -> pd.Series:
    score = pd.Series(4.0, index=part_alimentaire.index)
    for seuil, valeur in sorted(FES_SEUILS, reverse=True):
        score = score.mask(part_alimentaire < seuil, valeur)
    return score.where(part_alimentaire.notna())


def indicateur_impact_cari() -> tuple[pd.DataFrame, pd.DataFrame]:
    """IMPACT : console CARI du PAM, édition 2021, sur les ménages bénéficiaires.

    Calculé sur les seuls ménages enquêtés, donc attribuable au programme,
    contrairement à l'IPC communal resté en variable de contexte."""
    menages = _lire_proc('menages')
    menages['fcs'] = calculer_fcs(menages)
    menages['rcsi'] = calculer_rcsi(menages)
    menages['lcs_classe'] = classer_lcs(menages)

    menages['part_alimentaire_%'] = np.where(
        menages['depenses_totales_htg'].notna() & (menages['depenses_totales_htg'] > 0),
        menages['depenses_alimentaires_htg'] / menages['depenses_totales_htg'] * 100.0,
        np.nan,
    )

    # Domaine statut courant : FCS module par le rCSI.
    statut = pd.Series(np.nan, index=menages.index)
    acceptable = menages['fcs'] > FCS_BORDERLINE_MAX
    limite = (menages['fcs'] > FCS_POOR_MAX) & ~acceptable
    pauvre = menages['fcs'] <= FCS_POOR_MAX
    sous_stress = menages['rcsi'] >= RCSI_SEUIL_STRESS

    statut = statut.mask(acceptable & ~sous_stress, 1.0)
    statut = statut.mask(acceptable & sous_stress, 2.0)
    statut = statut.mask(limite, 3.0)
    statut = statut.mask(pauvre, 4.0)

    # Un rCSI manquant rend la comparaison au seuil fausse plutot qu'inconnue :
    # sans ce garde-fou, un menage a consommation acceptable dont le module de
    # strategies n'a pas ete rempli serait classe en securite alimentaire, alors
    # que rien ne permet de l'affirmer. Le biais irait systematiquement dans le
    # sens rassurant, ce qui est le pire sens pour un indicateur d'alerte.
    statut = statut.mask(menages['rcsi'].isna())
    menages['cari_statut_courant'] = statut

    # Domaine capacite d'adaptation : part alimentaire et strategies LCS.
    menages['cari_score_fes'] = score_fes(menages['part_alimentaire_%'])
    menages['cari_score_lcs'] = menages['lcs_classe'].map(LCS_SCORES).astype('float')
    menages['cari_capacite'] = menages[['cari_score_fes', 'cari_score_lcs']].mean(axis=1)

    # Classe finale : moyenne des deux domaines, arrondie au plus proche, les
    # demis vers le haut. Arrondir systematiquement au superieur, comme le
    # ferait un ceil, decalerait toute la population d'une classe vers la
    # severite et surestimerait l'insecurite mesuree.
    moyenne = menages[['cari_statut_courant', 'cari_capacite']].mean(axis=1)
    complet = menages['cari_statut_courant'].notna() & menages['cari_capacite'].notna()
    menages['cari_classe'] = np.where(complet, np.floor(moyenne + 0.5).clip(1, 4), np.nan)

    def calcul(sous: pd.DataFrame) -> pd.DataFrame:
        valide = sous.dropna(subset=['cari_classe'])
        if valide.empty:
            return pd.DataFrame()
        table = (valide.groupby('mois', as_index=False)
                       .agg(n_menages_cari=('cari_classe', 'size'),
                            valeur=('cari_classe',
                                    lambda s: s.isin(CARI_INSECURITE).mean() * 100.0),
                            rcsi_median=('rcsi', 'median'),
                            part_alimentaire_mediane=('part_alimentaire_%', 'median')))
        enquetes = (sous.groupby('mois', as_index=False).size()
                        .rename(columns={'size': 'n_enquetes'}))
        table = table.merge(enquetes, on='mois', how='left')
        table['taux_exclusion_cari_%'] = (
            (1 - table['n_menages_cari'] / table['n_enquetes']) * 100.0).round(1)
        table['code'] = 'CARI_INSEC'
        return table

    agrege = ventiler(menages, calcul)

    # Le taux d'exclusion accompagne l'indicateur au lieu de rester dans une
    # trace d'execution. CARI exige quatre modules complets : si un cycle
    # d'enquete perd une part notable de son echantillon, la valeur publiee
    # porte sur une population qui n'est plus celle qui etait echantillonnee, et
    # le lecteur doit pouvoir en juger.
    exclus = int(menages['cari_classe'].isna().sum())
    if exclus:
        part = exclus / len(menages) * 100
        print(f'  CARI : {exclus} menages exclus sur {len(menages)} ({part:.1f} %), '
              f'module FCS, rCSI, LCS ou depenses incomplet')

    colonnes = ['mois', 'code', 'perimetre', 'valeur', 'n_menages_cari', 'n_enquetes',
                'taux_exclusion_cari_%', 'rcsi_median', 'part_alimentaire_mediane']
    return agrege[colonnes], menages


def contexte_ipc_communal() -> pd.DataFrame:
    """Hors Logframe : décrit des communes entières, que le programme ne peut
    pas déplacer à son échelle, mais situe le milieu des ménages suivis."""
    ipc = _lire_raw('ipc')
    poids = {e['commune']: e['eleves_inscrits'] for e in SCHOOLS}
    ipc['poids'] = ipc['commune'].map(poids).fillna(1.0)
    ipc['produit'] = ipc['pct_menages_phase3_plus'] * ipc['poids']

    agrege = (ipc.groupby('periode', as_index=False)
                 .agg(produit=('produit', 'sum'), poids=('poids', 'sum'),
                      niveau_national=('niveau_national_publie_%', 'first'))
                 .rename(columns={'periode': 'mois'}))
    agrege['ipc_communes_programme_%'] = agrege['produit'] / agrege['poids']
    return agrege[['mois', 'ipc_communes_programme_%', 'niveau_national']]


def indicateur_effet1_retention() -> pd.DataFrame:
    """EFFET 1 : taux de frequentation, agrege sur les presences totales."""
    reg = _lire_proc('registres')
    reg['departement'] = reg['ecole_id'].map(_departement_par_ecole())
    reg['maximum_theorique'] = reg['eleves_inscrits'] * reg['jours_classe']
    valide = reg.dropna(subset=['total_presences', 'maximum_theorique'])

    def calcul(sous: pd.DataFrame) -> pd.DataFrame:
        if sous.empty:
            return pd.DataFrame()
        table = (sous.groupby('mois', as_index=False)
                     .agg(presences=('total_presences', 'sum'),
                          maximum=('maximum_theorique', 'sum')))
        table['valeur'] = table['presences'] / table['maximum'] * 100.0
        table['code'] = 'RETENTION'
        return table[['mois', 'code', 'valeur']]

    return ventiler(valide, calcul)


def calculer_fcs(menages: pd.DataFrame) -> pd.Series:
    """Exige les huit groupes : imputer un manquant à zéro ferait basculer le
    ménage en consommation pauvre et gonflerait la sévérité mesurée."""
    colonnes = [f'fcs_{groupe}' for groupe in FCS_WEIGHTS]
    jours = menages[colonnes]
    complet = jours.notna().all(axis=1)
    poids = np.array([FCS_WEIGHTS[g] for g in FCS_WEIGHTS])
    score = jours.to_numpy(dtype=float) @ poids
    return pd.Series(np.where(complet, score, np.nan), index=menages.index, name='fcs')


def indicateur_effet2_fcs() -> tuple[pd.DataFrame, pd.DataFrame]:
    """EFFET 2 : part des menages atteignant le seuil FCS du programme."""
    menages = _lire_proc('menages')
    menages['fcs'] = calculer_fcs(menages)

    # Classification sur les bornes ajustees Haiti (28 / 42), pas sur les bornes
    # standard : voir la note de config.FCS_POOR_MAX.
    menages['classe_fcs'] = pd.cut(
        menages['fcs'],
        bins=[-np.inf, FCS_POOR_MAX, FCS_BORDERLINE_MAX, np.inf],
        labels=['Pauvre', 'Limite', 'Acceptable'],
    )

    valide = menages.dropna(subset=['fcs'])

    def calcul(sous: pd.DataFrame) -> pd.DataFrame:
        if sous.empty:
            return pd.DataFrame()
        table = (sous.groupby('mois', as_index=False)
                     .agg(n_menages=('fcs', 'size'),
                          fcs_median=('fcs', 'median'),
                          valeur=('fcs', lambda s: (s >= TARGETS['FCS']).mean() * 100.0)))
        table['code'] = 'FCS_COVERAGE'

        # Repartition entre classes de consommation : deux programmes peuvent
        # afficher la meme couverture tout en ayant des parts de menages en
        # consommation pauvre tres differentes, ce qui n'appelle pas la meme
        # reponse.
        parts = (sous.groupby(['mois', 'classe_fcs'], observed=False).size()
                     .groupby(level='mois').transform(lambda s: s / s.sum() * 100.0)
                     .unstack(fill_value=0.0)
                     .rename(columns={'Pauvre': 'pct_fcs_pauvre',
                                      'Limite': 'pct_fcs_limite',
                                      'Acceptable': 'pct_fcs_acceptable'})
                     .round(1).reset_index())
        return table.merge(parts, on='mois', how='left')

    agrege = ventiler(valide, calcul)

    n_exclus = int(menages['fcs'].isna().sum())
    if n_exclus:
        print(f'  FCS : {n_exclus} menages exclus du calcul (groupe alimentaire manquant)')

    colonnes = ['mois', 'code', 'perimetre', 'valeur', 'fcs_median',
                'pct_fcs_pauvre', 'pct_fcs_limite', 'pct_fcs_acceptable']
    return agrege[[c for c in colonnes if c in agrege.columns]], menages


def indicateur_effet3_cooperatives(macro: pd.DataFrame) -> pd.DataFrame:
    """Déflaté par l'indice des prix IHSI, jamais par le change : la gourde est
    stable alors que les prix montent de 52 %. D'où +93 % de croissance
    nominale contre +27 % en réel, écart que le nominal ferait passer pour un
    gain de revenu."""
    coop = _lire_proc('cooperatives').dropna(subset=['ventes_htg']).copy()

    # Les identifiants portent le departement en trois lettres (COOP-ART-01).
    # Les cooperatives fournisseuses ne couvrent pas l'Ouest, qui n'apparaitra
    # donc pas dans la ventilation de cet effet.
    prefixes = {d[:3].upper(): d for d in {e['departement'] for e in SCHOOLS}}
    coop['departement'] = coop['cooperative_id'].str.split('-').str[1].map(prefixes)

    def calcul(sous: pd.DataFrame) -> pd.DataFrame:
        if sous.empty:
            return pd.DataFrame()
        mensuel = sous.groupby('mois', as_index=False).agg(ventes_nominales=('ventes_htg', 'sum'))
        mensuel = mensuel.merge(macro[['mois', 'indice_prix']], on='mois',
                                how='left').sort_values('mois')
        mensuel['ventes_reelles'] = mensuel['ventes_nominales'] / mensuel['indice_prix']

        base_nominale = mensuel['ventes_nominales'].iloc[0]
        base_reelle = mensuel['ventes_reelles'].iloc[0]
        mensuel['croissance_nominale_%'] = (mensuel['ventes_nominales'] / base_nominale - 1.0) * 100.0
        mensuel['valeur'] = (mensuel['ventes_reelles'] / base_reelle - 1.0) * 100.0
        mensuel['code'] = 'COOP_GROWTH'

        # Une croissance cumulee vaut zero au mois de reference, par
        # construction. Comparee d'emblee a la cible de fin de projet, elle
        # afficherait un rouge structurel qui n'apprend rien sur la performance.
        # La cible est donc etalee au prorata de l'avancement, comme pour
        # l'execution budgetaire.
        rang = np.arange(len(mensuel))
        duree = max(len(mensuel) - 1, 1)
        mensuel['cible_dynamique'] = TARGETS['COOP_GROWTH'] * rang / duree
        return mensuel[['mois', 'code', 'valeur', 'croissance_nominale_%', 'cible_dynamique']]

    return ventiler(coop, calcul)


def indicateur_extrant1_repas() -> pd.DataFrame:
    """EXTRANT 1 : repas servis par jour de classe, tous sites confondus."""
    repas = _lire_proc('repas').dropna(subset=['repas_servis']).copy()
    repas['departement'] = repas['ecole_id'].map(_departement_par_ecole())

    def calcul(sous: pd.DataFrame) -> pd.DataFrame:
        if sous.empty:
            return pd.DataFrame()
        table = (sous.groupby('mois', as_index=False)
                     .agg(total_repas=('repas_servis', 'sum'),
                          jours_service=('date_service', 'nunique')))
        table['valeur'] = table['total_repas'] / table['jours_service']
        table['code'] = 'MEALS'
        return table[['mois', 'code', 'valeur']]

    return ventiler(repas, calcul)


def indicateur_extrant2_achat_local() -> pd.DataFrame:
    """EXTRANT 2 : part des achats locaux dans la depense d'approvisionnement."""
    achats = _lire_proc('procurement').dropna(subset=['montant_htg', 'origine'])

    pivot = (achats.pivot_table(index='mois', columns='origine', values='montant_htg',
                                aggfunc='sum', fill_value=0.0)
                   .reset_index())
    for colonne in ('Local', 'Import'):
        if colonne not in pivot.columns:
            pivot[colonne] = 0.0

    total = pivot['Local'] + pivot['Import']
    pivot['valeur'] = np.where(total > 0, pivot['Local'] / total * 100.0, np.nan)
    pivot['code'] = 'LOCAL_RATIO'
    # L'approvisionnement est centralise : une ligne d'achat n'appartient a
    # aucun departement, l'indicateur ne se ventile donc pas.
    pivot['perimetre'] = PROGRAMME
    return pivot[['mois', 'code', 'perimetre', 'valeur']]


def indicateur_activites_budget() -> pd.DataFrame:
    """Le jalon de 75 % au mois 9 est étalé au prorata pour donner une cible
    mensuelle : 75 x m / 9, plafonnée à 100 %."""
    budget = _lire_raw('budget').sort_values('mois').reset_index(drop=True)
    budget['cumul_depense_usd'] = budget['depense_reelle_usd'].cumsum()
    budget['valeur'] = budget['cumul_depense_usd'] / budget['budget_total_projet_usd'] * 100.0

    rang = np.arange(1, len(budget) + 1)
    budget['cible_dynamique'] = np.minimum(TARGETS['BUDGET_EXEC'] * rang / BUDGET_JALON_MOIS, 100.0)
    budget['code'] = 'BUDGET_EXEC'
    # Le budget est suivi au niveau du projet, sans imputation departementale.
    budget['perimetre'] = PROGRAMME
    return budget[['mois', 'code', 'perimetre', 'valeur', 'cible_dynamique']]


def ratio_atteinte(valeur: float, cible: float, code: str) -> float:
    """Part de la cible atteinte, orientee selon le sens de l'indicateur."""
    if pd.isna(valeur) or pd.isna(cible):
        return np.nan
    if code in LOWER_IS_BETTER:
        # La cible est un plafond : rester dessous vaut 100 % d'atteinte.
        return np.inf if valeur <= 0 else cible / valeur
    if cible == 0:
        # Cible nulle au mois de reference d'un indicateur cumule : ne rien
        # avoir perdu suffit a etre dans les clous.
        return 1.0 if valeur >= 0 else 0.0
    return valeur / cible


def evaluer_statut(ratio: float) -> str:
    if pd.isna(ratio):
        return 'Non renseigne'
    if ratio >= 1.0:
        return 'Atteint'
    if ratio >= THRESHOLDS['WARN']:
        return 'En risque'
    return 'Critique'


FEUX = {'Atteint': 'Vert', 'En risque': 'Jaune', 'Critique': 'Rouge', 'Non renseigne': 'Gris'}


def facteurs_de_risque(macro: pd.DataFrame) -> pd.DataFrame:
    """Table mensuelle des variables exogenes du Logframe."""
    securite = _lire_raw('securite')
    agrege_secu = (securite.groupby('mois', as_index=False)
                           .agg(nb_incidents=('nb_incidents', 'sum'),
                                nb_routes_bloquees=('nb_routes_bloquees', 'sum')))

    repas = _lire_proc('repas').dropna(subset=['repas_servis'])
    fermetures = (repas.assign(ferme=lambda d: (d['repas_servis'] == 0).astype(int))
                       .groupby('mois', as_index=False)
                       .agg(jours_ecole_perdus=('ferme', 'sum'),
                            jours_service_total=('ferme', 'size')))
    fermetures['taux_fermeture_%'] = (
        fermetures['jours_ecole_perdus'] / fermetures['jours_service_total'] * 100.0
    )

    risques = (macro.merge(agrege_secu, on='mois', how='left')
                    .merge(fermetures, on='mois', how='left')
                    .sort_values('mois'))
    return risques


def assembler(series: list[pd.DataFrame]) -> pd.DataFrame:
    """Empile les OVI, applique cibles, ratios et feux tricolores."""
    table = pd.concat(series, ignore_index=True)
    if 'perimetre' not in table.columns:
        table['perimetre'] = PROGRAMME
    table['perimetre'] = table['perimetre'].fillna(PROGRAMME)

    # Cible : constante issue de config, sauf pour l'execution budgetaire dont
    # la cible suit le calendrier de decaissement.
    table['cible'] = table['code'].map(TARGETS)
    if 'cible_dynamique' in table.columns:
        table['cible'] = table['cible_dynamique'].where(
            table['cible_dynamique'].notna(), table['cible']
        )
        table = table.drop(columns=['cible_dynamique'])

    # Une cible exprimee en volume vaut pour le programme entier. Comparer les
    # repas servis d'un seul departement aux 5 000 repas attendus de dix-huit
    # ecoles condamnerait chaque departement a l'echec par construction. La
    # cible est donc repartie au prorata des effectifs inscrits, alors qu'une
    # cible exprimee en taux s'applique telle quelle a n'importe quel perimetre.
    effectifs = {}
    total_eleves = sum(e['eleves_inscrits'] for e in SCHOOLS)
    for ecole in SCHOOLS:
        effectifs[ecole['departement']] = effectifs.get(ecole['departement'], 0) + ecole['eleves_inscrits']
    part = table['perimetre'].map(
        lambda p: 1.0 if p == PROGRAMME else effectifs.get(p, 0) / total_eleves
    )
    en_volume = table['code'].isin(CIBLES_EN_VOLUME)
    table['cible'] = table['cible'].where(~en_volume, table['cible'] * part)

    meta = pd.DataFrame(LOGFRAME_META).T.rename_axis('code').reset_index()
    table = table.merge(meta, on='code', how='left')

    table['sens'] = np.where(table['code'].isin(LOWER_IS_BETTER), 'plafond', 'plancher')
    table['ratio_atteinte'] = [
        ratio_atteinte(v, c, code)
        for v, c, code in zip(table['valeur'], table['cible'], table['code'])
    ]
    table['statut'] = table['ratio_atteinte'].map(evaluer_statut)
    table['feu'] = table['statut'].map(FEUX)
    table['alerte_critique'] = table['ratio_atteinte'] < THRESHOLDS['CRIT']

    table['niveau'] = pd.Categorical(table['niveau'], categories=ORDRE_NIVEAUX, ordered=True)
    colonnes = ['mois', 'perimetre', 'niveau', 'code', 'narratif', 'indicateur',
                'valeur', 'unite', 'cible', 'sens', 'ratio_atteinte', 'statut',
                'feu', 'alerte_critique', 'source', 'croissance_nominale_%',
                'fcs_median', 'pct_fcs_pauvre', 'pct_fcs_limite', 'pct_fcs_acceptable',
                'n_menages_cari', 'n_enquetes', 'taux_exclusion_cari_%',
                'rcsi_median', 'part_alimentaire_mediane']
    colonnes = [c for c in colonnes if c in table.columns]
    return table[colonnes].sort_values(['perimetre', 'mois', 'niveau']).reset_index(drop=True)


def dernier_etat(table: pd.DataFrame) -> pd.DataFrame:
    """Derniere valeur disponible par indicateur et par perimetre."""
    # drop_duplicates plutot que groupby().last() : ce dernier remonte la
    # derniere valeur non nulle colonne par colonne, ce qui recomposerait une
    # ligne a partir de mois differents.
    dernier = (table.dropna(subset=['valeur'])
                    .sort_values('mois')
                    .drop_duplicates(subset=['code', 'perimetre'], keep='last')
                    .reset_index(drop=True))
    dernier['niveau'] = pd.Categorical(dernier['niveau'], categories=ORDRE_NIVEAUX, ordered=True)
    return dernier.sort_values(['perimetre', 'niveau']).reset_index(drop=True)


def main() -> None:
    DATA_PROC.mkdir(parents=True, exist_ok=True)
    print('Calcul des indicateurs du Logframe')

    macro = contexte_macro()
    fcs_serie, _ = indicateur_effet2_fcs()
    cari_serie, _ = indicateur_impact_cari()

    table = assembler([
        cari_serie,
        indicateur_effet1_retention(),
        fcs_serie,
        indicateur_effet3_cooperatives(macro),
        indicateur_extrant1_repas(),
        indicateur_extrant2_achat_local(),
        indicateur_activites_budget(),
    ])
    table.to_csv(DATA_PROC / PROC_FILES['indicateurs'], index=False, encoding=ENCODING)

    dernier = dernier_etat(table)
    dernier.to_csv(DATA_PROC / PROC_FILES['logframe'], index=False, encoding=ENCODING)

    # L'IPC communal quitte le Logframe mais reste suivi : il situe le contexte
    # dans lequel evoluent les menages, sans etre attribuable au programme.
    risques = facteurs_de_risque(macro).merge(contexte_ipc_communal(), on='mois', how='left')
    risques.to_csv(DATA_PROC / PROC_FILES['risques'], index=False, encoding=ENCODING)

    print(f'\n  {PROC_FILES["indicateurs"]:<26} {len(table):>5} points de serie')
    print(f'  {PROC_FILES["logframe"]:<26} {len(dernier):>5} indicateurs')
    print(f'  {PROC_FILES["risques"]:<26} {len(risques):>5} mois\n')

    perimetres = [p for p in dernier['perimetre'].unique() if p != PROGRAMME]
    print(f'Périmètres calculés : {PROGRAMME} + {len(perimetres)} départements '
          f'({", ".join(sorted(perimetres))})\n')

    print(f'État du Logframe à la dernière valeur disponible ({PROGRAMME})')
    print(f'  {"Niveau":<10} {"Indicateur":<42} {"Mois":<8} {"Valeur":>10} {"Cible":>8}  Statut')
    for _, ligne in dernier[dernier['perimetre'] == PROGRAMME].iterrows():
        alerte = '  <-- alerte' if ligne['alerte_critique'] else ''
        print(f'  {str(ligne["niveau"]):<10} {ligne["indicateur"][:42]:<42} {ligne["mois"]:<8} '
              f'{ligne["valeur"]:>10.1f} {ligne["cible"]:>8.1f}  {ligne["statut"]}{alerte}')

    # C'est sur la fréquentation que la ventilation change le plus la lecture :
    # l'agrégat national masque vingt-cinq points d'écart entre départements.
    retention = dernier[(dernier['code'] == 'RETENTION') & (dernier['perimetre'] != PROGRAMME)]
    if not retention.empty:
        print(f'\nEFFET 1 par département, cible {TARGETS["RETENTION"]:.0f} %')
        for _, ligne in retention.sort_values('valeur').iterrows():
            print(f'  {ligne["perimetre"]:<14} {ligne["valeur"]:>6.1f} %   {ligne["statut"]}')


if __name__ == '__main__':
    main()
