from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import (
    BUDGET_TOTAL_USD, CHOCS_CLIMATIQUES, DATA_RAW, DATA_REF, ENCODING,
    ESCALADE_DEPARTEMENTALE, ESCALADE_MOIS_PLEIN, EXPOSITION_SECURITE,
    LCS_STRATEGIES, RANDOM_SEED, RAW_EXTERNAL, RAW_KOBO, RCSI_WEIGHTS,
    REF_FILES, SCHOOLS,
)

ENQUETEURS = (
    'J. Pierre', 'M. Jean-Baptiste', 'R. Dorvil', 'S. Charles', 'W. Alexis',
    'N. Cadet', 'F. Louis', 'G. Etienne',
)

PRODUITS_LOCAUX = ('Riz local', 'Mais moulu', 'Haricot noir', 'Patate douce', 'Banane plantain')
PRODUITS_IMPORTES = ('Riz importe', 'Huile vegetale', 'Farine de ble', 'Lait en poudre', 'Sucre')


def charger_taux_reel() -> pd.DataFrame:
    fx = pd.read_csv(DATA_REF / REF_FILES['change'], encoding=ENCODING)
    fx['date'] = pd.to_datetime(fx['date'])
    return fx.sort_values('date').reset_index(drop=True)


def charger_inflation_reelle(months: pd.DatetimeIndex) -> pd.DataFrame:
    """`source_valeur` distingue le publié du reconstitué : un chiffre officiel
    et une interpolation ne se citent pas de la même façon."""
    ancres = pd.read_csv(DATA_REF / REF_FILES['inflation'], encoding=ENCODING)
    ancres['mois'] = pd.PeriodIndex(ancres['mois'], freq='M')

    calendrier = pd.DataFrame({'mois': months.to_period('M')})
    serie = calendrier.merge(ancres, on='mois', how='left').sort_values('mois')

    publie = serie['inflation_glissement_annuel_%'].notna()
    serie['inflation_glissement_annuel_%'] = (
        serie['inflation_glissement_annuel_%'].interpolate().bfill().ffill()
    )
    serie['source_valeur'] = np.where(publie, 'publie', 'interpole')
    serie['source'] = serie['source'].fillna('interpolation lineaire entre publications')

    # Indice des prix reconstruit a partir du glissement annuel : un rythme
    # annuel de g % correspond a (1 + g) ** (1/12) par mois.
    facteur = (1.0 + serie['inflation_glissement_annuel_%'] / 100.0) ** (1 / 12)
    serie['indice_prix'] = facteur.cumprod() / facteur.iloc[0]
    return serie


def charger_securite_reelle(months: pd.DatetimeIndex) -> pd.DataFrame:
    """Les bilans BINUH donnent la forme temporelle de la violence. Les
    comptages communaux restent simulés : un bilan national de victimes ne se
    découpe pas en incidents par commune."""
    trimestres = pd.read_csv(DATA_REF / REF_FILES['securite'], encoding=ENCODING)
    trimestres['periode'] = pd.PeriodIndex(trimestres['trimestre'], freq='Q')

    calendrier = pd.DataFrame({'mois': months.to_period('M')})
    calendrier['periode'] = calendrier['mois'].map(lambda m: m.asfreq('Q'))
    serie = calendrier.merge(trimestres, on='periode', how='left').sort_values('mois')
    serie['personnes_tuees'] = serie['personnes_tuees'].ffill().bfill()

    # Les victimes sont comptees par trimestre : on ramene au rythme mensuel.
    serie['tues_par_mois'] = serie['personnes_tuees'] / 3.0
    serie['intensite'] = serie['tues_par_mois'] / serie['tues_par_mois'].iloc[0]
    return serie


def escalade_departementale(months: pd.DatetimeIndex) -> pd.DataFrame:
    """Le bilan national stagne alors que la violence se déplace vers
    l'Artibonite et le Centre."""
    periodes = months.to_period('M')
    plein = pd.Period(ESCALADE_MOIS_PLEIN, freq='M')
    duree = max((plein - periodes[0]).n, 1)
    progression = np.clip(np.arange(len(periodes)) / duree, 0.0, 1.0)

    grille = pd.DataFrame(index=periodes)
    for departement, cible in ESCALADE_DEPARTEMENTALE.items():
        grille[departement] = 1.0 + (cible - 1.0) * progression
    return grille


def charger_chocs_climatiques(months: pd.DatetimeIndex) -> pd.DataFrame:
    """Un cyclone est daté et localisé. Melissa frappe le Sud, précisément le
    département le moins exposé aux gangs."""
    departements = sorted({e['departement'] for e in SCHOOLS})
    grille = pd.DataFrame(0.0, index=months.to_period('M'), columns=departements)

    for choc in CHOCS_CLIMATIQUES:
        depart = pd.Period(choc['mois'], freq='M')
        for decalage, remanence in enumerate(choc['remanence']):
            mois = depart + decalage
            if mois not in grille.index:
                continue
            for departement, part in choc['departements'].items():
                if departement in grille.columns:
                    grille.loc[mois, departement] = max(
                        grille.loc[mois, departement], remanence * part
                    )
    return grille


def build_month_index() -> pd.DatetimeIndex:
    """Mois entierement couverts par la serie de taux reelle de la BRH."""
    fx = charger_taux_reel()
    debut = fx['date'].min().to_period('M')
    fin = fx['date'].max().to_period('M')
    return pd.period_range(debut, fin, freq='M').to_timestamp(how='end').normalize()


def build_context(months: pd.DatetimeIndex, rng: np.random.Generator) -> pd.DataFrame:
    """Change et inflation viennent des publications, insécurité et climat sont
    simulés. La gourde étant stable pendant que les prix montent de 19 à 31 %
    par an, c'est l'indice des prix qui pilote les coûts, pas le change.

    Piège pour la Phase 4 : le change plat ne porte aucun signal, et l'inflation
    décroît pendant que l'insécurité croît. Une corrélation inflation /
    fréquentation scolaire sera donc fallacieuse. Le canal causal de l'inflation
    passe par les prix, la consommation des ménages et le budget."""
    n = len(months)
    t = np.arange(n)

    fx = charger_taux_reel()
    fx['mois'] = fx['date'].dt.to_period('M')
    taux_mensuel = fx.groupby('mois')['taux_reference_usd_htg'].mean()

    inflation = charger_inflation_reelle(months)
    securite = charger_securite_reelle(months)
    climat = charger_chocs_climatiques(months)
    escalade = escalade_departementale(months)

    # Le niveau national vient du BINUH ; le bruit mensuel reste simule, les
    # bilans n'etant publies qu'au trimestre.
    intensite_securite = np.clip(
        securite['intensite'].to_numpy() * rng.normal(1.0, 0.07, n), 0.3, None
    )

    contexte = pd.DataFrame(
        {
            'mois': months,
            'taux_change': months.to_period('M').map(taux_mensuel).to_numpy(dtype=float),
            'indice_prix': inflation['indice_prix'].to_numpy(),
            'inflation_%': inflation['inflation_glissement_annuel_%'].to_numpy(),
            'intensite_securite': intensite_securite,
            'tues_national_mois': securite['tues_par_mois'].to_numpy(),
            # Moyenne nationale du choc, conservee pour les series agregees.
            'choc_climat': climat.mean(axis=1).to_numpy(),
        }
    )
    # Intensite du choc par departement, en colonnes 'choc_<departement>'.
    for departement in climat.columns:
        contexte[f'choc_{departement}'] = climat[departement].to_numpy()

    # Intensite securitaire par departement : niveau national du BINUH module
    # par l'escalade geographique documentee.
    for departement in escalade.columns:
        contexte[f'secu_{departement}'] = (
            contexte['intensite_securite'].to_numpy() * escalade[departement].to_numpy()
        )
    return contexte


def choc_departement(ligne: pd.Series, departement: str) -> float:
    return float(ligne.get(f'choc_{departement}', ligne['choc_climat']))


def securite_departement(ligne: pd.Series, departement: str) -> float:
    return float(ligne.get(f'secu_{departement}', ligne['intensite_securite']))


def _corrupt_label(valeur: str, rng: np.random.Generator) -> str:
    """Incohérences de saisie en texte libre : casse, espaces, lettre avalée."""
    choix = rng.integers(0, 6)
    if choix == 0:
        return valeur.upper()
    if choix == 1:
        return valeur.lower()
    if choix == 2:
        return f'  {valeur} '
    if choix == 3:
        return valeur[:-1] if len(valeur) > 3 else valeur  # lettre finale oubliee
    if choix == 4:
        return valeur.replace('e', 'é', 1)  # accent combinant colle
    return valeur


def _blank_out(valeurs: np.ndarray, taux: float, rng: np.random.Generator) -> list:
    sortie = list(valeurs)
    for i in np.flatnonzero(rng.random(len(sortie)) < taux):
        sortie[i] = ''
    return sortie


def _format_dates_melangees(dates: pd.Series, rng: np.random.Generator) -> list:
    """Melange trois formats de date, comme un export multi-appareils."""
    sortie = []
    for d in dates:
        choix = rng.integers(0, 3)
        if choix == 0:
            sortie.append(d.strftime('%Y-%m-%dT%H:%M:%S'))
        elif choix == 1:
            sortie.append(d.strftime('%d/%m/%Y %H:%M'))
        else:
            sortie.append(d.strftime('%Y-%m-%d'))
    return sortie


def _ajouter_doublons(df: pd.DataFrame, taux: float, rng: np.random.Generator,
                      col_uuid: str | None = None) -> pd.DataFrame:
    """Resoumissions : meme unite statistique, identifiant de soumission different."""
    n_dup = max(1, int(len(df) * taux))
    idx = rng.choice(len(df), size=n_dup, replace=False)
    doublons = df.iloc[idx].copy()
    if col_uuid is not None:
        doublons[col_uuid] = [f'dup-{i:05d}' for i in range(n_dup)]
    return pd.concat([df, doublons], ignore_index=True)


def generate_schools_master() -> pd.DataFrame:
    """Referentiel des ecoles ciblees."""
    return pd.DataFrame(list(SCHOOLS))


def generate_exchange_rate(ctx: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Cotations réelles de la BRH. Le taux de la dernière séance ouvrée est
    reporté sur week-ends et fériés. Seul l'écart achat/vente est reconstitué."""
    debut = ctx['mois'].iloc[0].to_period('M').to_timestamp(how='start')
    fin = ctx['mois'].iloc[-1]
    jours = pd.date_range(debut, fin, freq='D')

    reel = charger_taux_reel().set_index('date')['taux_reference_usd_htg']
    reference = reel.reindex(jours).ffill().bfill()

    seances = reel.index.normalize()
    spread = rng.uniform(0.45, 0.75, len(jours))

    return pd.DataFrame(
        {
            'date': jours.strftime('%Y-%m-%d'),
            'taux_achat_usd_htg': np.round(reference.to_numpy() - spread, 4),
            'taux_vente_usd_htg': np.round(reference.to_numpy() + spread, 4),
            'taux_reference_usd_htg': np.round(reference.to_numpy(), 4),
            'seance_cotee': np.isin(jours.normalize(), seances),
        }
    )


def generate_inflation(ctx: pd.DataFrame) -> pd.DataFrame:
    """Indice des prix a la consommation, ancre sur les publications de l'IHSI."""
    inflation = charger_inflation_reelle(pd.DatetimeIndex(ctx['mois']))
    return pd.DataFrame(
        {
            'mois': inflation['mois'].astype(str),
            'inflation_glissement_annuel_%': inflation['inflation_glissement_annuel_%'].round(2),
            'indice_prix_base_100': (inflation['indice_prix'] * 100).round(2),
            'source_valeur': inflation['source_valeur'],
            'source': inflation['source'],
        }
    )


def generate_security_incidents(ctx: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Le libellé de commune suit la convention de la source, en majuscules, et
    non celle des formulaires Kobo : la jointure se normalise en Phase 3."""
    lignes = []
    for ecole in SCHOOLS:
        exposition = EXPOSITION_SECURITE[ecole['exposition_securite']]
        for _, ligne in ctx.iterrows():
            choc = choc_departement(ligne, ecole['departement'])
            securite = securite_departement(ligne, ecole['departement'])
            lam = 2.5 * exposition * securite + 1.5 * exposition * choc
            n_incidents = int(rng.poisson(max(lam, 0.05)))
            lignes.append(
                {
                    'mois': ligne['mois'].strftime('%Y-%m'),
                    'commune': ecole['commune'].upper(),
                    'departement': ecole['departement'].upper(),
                    'nb_incidents': n_incidents,
                    'nb_routes_bloquees': int(rng.binomial(max(n_incidents, 0), 0.35)),
                }
            )
    return pd.DataFrame(lignes)


def generate_budget_execution(ctx: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Execution budgetaire mensuelle issue de la base finance."""
    n = len(ctx)
    budget_total_usd = BUDGET_TOTAL_USD
    prevu_mensuel = budget_total_usd / n

    # Deux forces opposees. Les couts locaux montent avec les prix, donc a
    # volume de repas constant il faut decaisser davantage, ce qui accelere la
    # consommation du budget. A l'inverse, un cyclone ou des routes coupees
    # suspendent les activites et freinent le decaissement.
    inflation_cumulee = ctx['indice_prix'] / ctx['indice_prix'].iloc[0] - 1.0
    facteur = np.clip(
        0.90 + 0.30 * inflation_cumulee
        - 0.30 * ctx['choc_climat']
        - 0.05 * (ctx['intensite_securite'] - 1.0),
        0.45, 1.40,
    )
    depense = prevu_mensuel * facteur * rng.normal(1.0, 0.04, n)

    return pd.DataFrame(
        {
            'mois': ctx['mois'].dt.strftime('%Y-%m'),
            'budget_prevu_usd': np.round(prevu_mensuel, 2),
            'depense_reelle_usd': np.round(depense, 2),
            'taux_change_applique': np.round(ctx['taux_change'], 2),
            'budget_total_projet_usd': budget_total_usd,
        }
    )


def generate_ipc(ctx: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Le niveau national vient des analyses CNSA/IPC, seule la dispersion entre
    communes est simulée. Plus d'un Haïtien sur deux est concerné."""
    ancres = pd.read_csv(DATA_REF / REF_FILES['ipc'], encoding=ENCODING)
    ancres['debut'] = pd.PeriodIndex(ancres['periode_debut'], freq='M')
    ancres['fin'] = pd.PeriodIndex(ancres['periode_fin'], freq='M')

    mois_periode = ctx['mois'].dt.to_period('M')
    exposition_moyenne = np.mean([EXPOSITION_SECURITE[e['exposition_securite']] for e in SCHOOLS])

    lignes = []
    for _, ancre in ancres.iterrows():
        # Une analyse IPC vaut sur une fenetre, pas sur un mois. On la rattache
        # au premier mois de la periode simulee couvert par cette fenetre, ce
        # qui rattrape les analyses commencees avant le debut de la periode.
        couverts = mois_periode[(mois_periode >= ancre['debut']) & (mois_periode <= ancre['fin'])]
        if couverts.empty:
            continue
        mois_publication = couverts.iloc[0]
        contexte = ctx[mois_periode == mois_publication].iloc[0]

        # Ecart de chaque commune a la moyenne : une commune plus exposee derive
        # au-dessus du niveau publie, une commune calme en dessous. Les ecarts
        # sont recentres pour que la moyenne des communes retombe sur le chiffre
        # national publie, qui est precisement une moyenne nationale.
        ecarts = {}
        for ecole in SCHOOLS:
            exposition = EXPOSITION_SECURITE[ecole['exposition_securite']]
            ecarts[ecole['ecole_id']] = (
                18.0 * (exposition - exposition_moyenne)
                + 6.0 * choc_departement(contexte, ecole['departement'])
                + 3.0 * (securite_departement(contexte, ecole['departement']) - 1.0)
            )
        recentrage = np.mean(list(ecarts.values()))

        for ecole in SCHOOLS:
            ecart = ecarts[ecole['ecole_id']] - recentrage
            pct = float(np.clip(ancre['pct_phase3_plus'] + ecart + rng.normal(0, 2.0), 5.0, 85.0))

            lignes.append(
                {
                    'periode': mois_publication.strftime('%Y-%m'),
                    'fenetre_analyse': f'{ancre["periode_debut"]} a {ancre["periode_fin"]}',
                    'commune': ecole['commune'],
                    'departement': ecole['departement'],
                    'pct_menages_phase3_plus': round(pct, 1),
                    'phase_ipc_dominante': 4 if pct >= 50 else (3 if pct >= 25 else 2),
                    'niveau_national_publie_%': ancre['pct_phase3_plus'],
                    'source': ancre['source'],
                }
            )
    return pd.DataFrame(lignes)


def generate_households(ctx: pd.DataFrame, rng: np.random.Generator,
                        n_par_cycle: int = 420) -> pd.DataFrame:
    """Les quatre modules qui alimentent CARI : FCS, rCSI, LCS et dépenses.

    Aucun score n'est calculé ici : un export Kobo contient des réponses brutes,
    le calcul appartient à la Phase 3."""
    cycles = ctx.iloc[::6]  # enquete semestrielle
    blocs = []

    for _, ligne in cycles.iterrows():
        n = n_par_cycle
        ecoles = rng.choice(len(SCHOOLS), size=n, replace=True)
        exposition = np.array([EXPOSITION_SECURITE[SCHOOLS[i]['exposition_securite']] for i in ecoles])

        # Facteur latent : negatif = menage plus vulnerable. Trois canaux, dont
        # celui des prix : c'est l'erosion cumulee du pouvoir d'achat, et non le
        # rythme d'inflation de l'annee, qui degrade la consommation. Sans ce
        # terme, l'inflation n'agirait sur aucun indicateur de bien-etre et la
        # matrice des risques du Logframe serait fausse.
        # La sensibilite reste moderee : au-dela, la quasi-totalite des menages
        # tombe sous le seuil FCS et l'indicateur sature, ce qui le rend aveugle
        # aux variations qu'il est justement charge de suivre.
        choc_par_menage = np.array(
            [choc_departement(ligne, SCHOOLS[i]['departement']) for i in ecoles]
        )
        securite_par_menage = np.array(
            [securite_departement(ligne, SCHOOLS[i]['departement']) for i in ecoles]
        )
        pression = (0.35 * (securite_par_menage - 1.0)
                    + 0.50 * choc_par_menage
                    + 0.55 * (ligne['indice_prix'] - 1.0))
        latent = rng.normal(0, 1, n) - 0.55 * exposition - pression

        def jours(moyenne: float, sensibilite: float, dispersion: float) -> np.ndarray:
            brut = moyenne + sensibilite * latent + rng.normal(0, dispersion, n)
            return np.clip(np.round(brut), 0, 7).astype(int)

        bloc = pd.DataFrame(
            {
                'menage_id': [f'MEN-{ligne["mois"]:%Y%m}-{i:04d}' for i in range(n)],
                'departement': [SCHOOLS[i]['departement'] for i in ecoles],
                'commune': [SCHOOLS[i]['commune'] for i in ecoles],
                'ecole_rattachement': [SCHOOLS[i]['ecole_id'] for i in ecoles],
                'enqueteur': rng.choice(ENQUETEURS, size=n),
                'taille_menage': np.clip(rng.poisson(5.2, n), 1, 15),
                'enfant_scolarise': rng.choice(['Oui', 'oui', 'OUI', 'Non', 'non', '1', '0'],
                                               size=n, p=[0.35, 0.2, 0.05, 0.2, 0.1, 0.05, 0.05]),
                'fcs_cereales': jours(6.5, 0.35, 0.5),
                'fcs_legumineuses': jours(3.3, 1.00, 1.0),
                'fcs_legumes': jours(3.9, 1.00, 1.1),
                'fcs_fruits': jours(1.7, 0.80, 0.9),
                'fcs_proteines_animales': jours(2.1, 1.00, 0.9),
                'fcs_lait': jours(1.3, 0.80, 0.8),
                'fcs_sucre': jours(4.1, 0.80, 1.2),
                'fcs_huile': jours(5.0, 0.70, 1.0),
                'depenses_alimentaires_htg': np.round(
                    rng.gamma(6.0, 1400.0, n) * ligne['indice_prix'], 2),
            }
        )

        # --- Module rCSI : frequence de recours sur les 7 derniers jours ------
        # Un menage vulnerable y recourt plus souvent. La restriction imposee aux
        # adultes pour nourrir les enfants, la plus lourde des cinq, est aussi
        # la plus sensible au facteur latent.
        def jours_strategie(moyenne: float, sensibilite: float) -> np.ndarray:
            brut = moyenne - sensibilite * latent + rng.normal(0, 1.0, n)
            return np.clip(np.round(brut), 0, 7).astype(int)

        bloc['rcsi_aliments_moins_preferes'] = jours_strategie(2.6, 1.00)
        bloc['rcsi_emprunt_nourriture'] = jours_strategie(1.0, 0.65)
        bloc['rcsi_reduction_portions'] = jours_strategie(2.0, 0.95)
        bloc['rcsi_restriction_adultes'] = jours_strategie(1.2, 0.85)
        bloc['rcsi_reduction_nombre_repas'] = jours_strategie(1.7, 0.90)

        # --- Module LCS : strategies de survie des moyens d'existence ---------
        # La probabilite de recours croit avec la vulnerabilite et decroit avec
        # la gravite : on depense ses economies avant de vendre sa terre. Comme
        # le classement retient la strategie la plus grave declaree parmi trois,
        # les probabilites unitaires doivent rester basses. Une base trop haute
        # rangerait un menage sur trois en strategie d'urgence, c'est-a-dire
        # ayant vendu sa terre, mendie ou bascule dans l'illegalite, ce qui ne
        # correspond a aucune enquete de terrain, meme en situation de crise.
        for gravite, probabilite_base in (('stress', 0.27), ('crise', 0.135), ('urgence', 0.049)):
            for strategie in LCS_STRATEGIES[gravite]:
                proba = np.clip(probabilite_base - 0.06 * latent, 0.005, 0.90)
                bloc[f'lcs_{strategie}'] = np.where(
                    rng.random(n) < proba, 'oui', 'non'
                )

        # --- Depenses totales : la part alimentaire monte quand on s'appauvrit -
        part_alimentaire = np.clip(0.58 - 0.07 * latent + rng.normal(0, 0.06, n), 0.25, 0.95)
        bloc['depenses_totales_htg'] = np.round(
            bloc['depenses_alimentaires_htg'].to_numpy() / part_alimentaire, 2
        )

        # Horodatage de soumission etale sur la periode de collecte.
        debut = ligne['mois'].to_period('M').to_timestamp(how='start')
        bloc['_submission_time'] = [
            debut + pd.Timedelta(days=int(d), hours=int(h))
            for d, h in zip(rng.integers(0, 20, n), rng.integers(7, 18, n))
        ]
        blocs.append(bloc)

    df = pd.concat(blocs, ignore_index=True)
    df.insert(0, '_uuid', [f'uuid-{i:06d}' for i in range(len(df))])

    # --- Erreurs de terrain --------------------------------------------------
    df['_submission_time'] = _format_dates_melangees(df['_submission_time'], rng)
    df['commune'] = [_corrupt_label(v, rng) if rng.random() < 0.30 else v for v in df['commune']]
    df['departement'] = [_corrupt_label(v, rng) if rng.random() < 0.20 else v for v in df['departement']]

    # Virgule decimale sur une partie des montants, plus sentinelle 999.
    depenses = []
    for v in df['depenses_alimentaires_htg']:
        tirage = rng.random()
        if tirage < 0.06:
            depenses.append('999')            # code de non-reponse saisi comme valeur
        elif tirage < 0.22:
            depenses.append(f'{v:.2f}'.replace('.', ','))
        else:
            depenses.append(f'{v:.2f}')
    df['depenses_alimentaires_htg'] = _blank_out(np.array(depenses, dtype=object), 0.04, rng)

    # Jours de consommation hors bornes (doigt qui derape sur le clavier).
    # Les taux restent bas a dessein : un formulaire Kobo impose ses champs
    # obligatoires, la non-reponse par question s'y compte en pourcents et non
    # en dizaines. L'enjeu n'est pas cosmetique, car les scores FCS, rCSI et
    # CARI exigent un module complet : quelques pourcents par question suffisent
    # a exclure une part importante de l'echantillon en analyse cas complets.
    for col in ('fcs_legumineuses', 'fcs_proteines_animales', 'fcs_lait'):
        valeurs = df[col].to_numpy().astype(object)
        for i in np.flatnonzero(rng.random(len(valeurs)) < 0.012):
            valeurs[i] = int(rng.choice([8, 9, 77, -1]))
        df[col] = _blank_out(valeurs, 0.015, rng)

    df['taille_menage'] = _blank_out(df['taille_menage'].to_numpy().astype(object), 0.02, rng)

    # Les modules rCSI et LCS viennent du meme formulaire, ils portent donc les
    # memes defauts : non-reponses, bornes depassees, variantes de oui/non.
    for colonne in (f'rcsi_{s}' for s in RCSI_WEIGHTS):
        valeurs = df[colonne].to_numpy().astype(object)
        for i in np.flatnonzero(rng.random(len(valeurs)) < 0.008):
            valeurs[i] = int(rng.choice([8, 99]))
        df[colonne] = _blank_out(valeurs, 0.012, rng)

    for gravite in LCS_STRATEGIES:
        for strategie in LCS_STRATEGIES[gravite]:
            colonne = f'lcs_{strategie}'
            valeurs = np.array(
                [rng.choice(['Oui', 'oui', 'OUI', '1']) if v == 'oui'
                 else rng.choice(['Non', 'non', '0'])
                 for v in df[colonne]],
                dtype=object,
            )
            df[colonne] = _blank_out(valeurs, 0.025, rng)

    df['depenses_totales_htg'] = _blank_out(
        df['depenses_totales_htg'].to_numpy().astype(object), 0.05, rng
    )

    return _ajouter_doublons(df, 0.035, rng, col_uuid='_uuid')


def generate_school_registers(ctx: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Registres de frequentation mensuels remontes par les directions d'ecole."""
    lignes = []
    for ecole in SCHOOLS:
        exposition = EXPOSITION_SECURITE[ecole['exposition_securite']]
        inscrits = ecole['eleves_inscrits']
        for _, ligne in ctx.iterrows():
            if ligne['mois'].month in (7, 8):  # vacances d'ete
                continue
            jours_classe = int(rng.integers(18, 23))

            # Deux composantes distinctes. Le niveau de base depend de la zone :
            # dans la zone metropolitaine sous controle des gangs, pres d'un
            # demi-million d'enfants sont deja hors des salles de classe, donc
            # la frequentation y part de bien plus bas qu'en province calme.
            # S'y ajoute l'aggravation dans le temps, portee par l'escalade
            # departementale, puis le choc climatique.
            taux = (0.955
                    - 0.12 * exposition
                    - 0.16 * exposition * (securite_departement(ligne, ecole['departement']) - 0.9)
                    - 0.10 * choc_departement(ligne, ecole['departement'])
                    + rng.normal(0, 0.018))
            taux = float(np.clip(taux, 0.35, 0.99))

            lignes.append(
                {
                    'mois': ligne['mois'].strftime('%Y-%m'),
                    'ecole_id': ecole['ecole_id'],
                    'commune': ecole['commune'],
                    'eleves_inscrits': inscrits,
                    'jours_classe': jours_classe,
                    'total_presences': int(round(inscrits * jours_classe * taux)),
                    'directeur_valide': rng.choice(['Oui', 'oui', 'Non', ''], p=[0.7, 0.15, 0.1, 0.05]),
                }
            )

    df = pd.DataFrame(lignes)

    # Erreurs : presences impossibles, communes incoherentes, cellules vides.
    presences = df['total_presences'].to_numpy().astype(object)
    for i in np.flatnonzero(rng.random(len(presences)) < 0.025):
        # Zero de trop a la saisie : depasse le maximum theorique.
        presences[i] = int(df['total_presences'].iloc[i]) * 10
    df['total_presences'] = _blank_out(presences, 0.02, rng)
    df['commune'] = [_corrupt_label(v, rng) if rng.random() < 0.25 else v for v in df['commune']]
    df['jours_classe'] = _blank_out(df['jours_classe'].to_numpy().astype(object), 0.015, rng)

    return _ajouter_doublons(df, 0.03, rng)


def generate_meals_served(ctx: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Fiches journalieres des cuisinieres : repas effectivement servis."""
    debut = ctx['mois'].iloc[0].to_period('M').to_timestamp(how='start')
    fin = ctx['mois'].iloc[-1]
    jours = pd.date_range(debut, fin, freq='D')
    jours = jours[(jours.dayofweek < 5) & (~jours.month.isin([7, 8]))]

    ctx_par_mois = ctx.set_index(ctx['mois'].dt.to_period('M'))

    lignes = []
    for ecole in SCHOOLS:
        exposition = EXPOSITION_SECURITE[ecole['exposition_securite']]
        inscrits = ecole['eleves_inscrits']
        for jour in jours:
            contexte = ctx_par_mois.loc[jour.to_period('M')]
            securite = securite_departement(contexte, ecole['departement'])
            climat = choc_departement(contexte, ecole['departement'])

            # Journee perdue : ecole fermee ou livraison bloquee.
            proba_fermeture = np.clip(0.012 + 0.055 * exposition * (securite - 0.9) + 0.09 * climat, 0.0, 0.6)
            if rng.random() < proba_fermeture:
                repas = 0
            else:
                taux = np.clip(
                    0.93
                    - 0.10 * exposition                        # niveau de base selon la zone
                    - 0.14 * exposition * (securite - 0.9)     # aggravation dans le temps
                    + rng.normal(0, 0.03),
                    0.3, 1.0,
                )
                repas = int(round(inscrits * taux))

            lignes.append(
                {
                    'date_service': jour.strftime('%Y-%m-%d'),
                    'ecole_id': ecole['ecole_id'],
                    'repas_servis': repas,
                    'cuisiniere': rng.choice(ENQUETEURS),
                }
            )

    df = pd.DataFrame(lignes)

    repas = df['repas_servis'].to_numpy().astype(object)
    tirages = rng.random(len(repas))
    for i in np.flatnonzero(tirages < 0.004):
        repas[i] = int(df['repas_servis'].iloc[i]) * 10  # zero de trop
    for i in np.flatnonzero((tirages >= 0.004) & (tirages < 0.006)):
        repas[i] = -int(df['repas_servis'].iloc[i])      # signe aberrant
    df['repas_servis'] = _blank_out(repas, 0.015, rng)

    return _ajouter_doublons(df, 0.02, rng)


def generate_procurement(ctx: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Le cyclone détruit les récoltes et l'insécurité coupe les axes vers les
    zones de production : la part locale s'effondre, mettant l'EXTRANT 2 en
    péril."""
    lignes = []
    for _, ligne in ctx.iterrows():
        # La part de depart est calee au-dessus de la cible de 70 % : une cible
        # de Logframe se fixe a partir d'une ligne de base atteignable, et c'est
        # la degradation sous l'effet des chocs qui doit declencher l'alerte.
        # L'offre locale depend de l'acces aux zones de production, et non de
        # l'insecurite moyenne du pays : l'Artibonite est le grenier rizicole
        # d'Haiti, c'est donc son escalade qui coupe l'approvisionnement. Le
        # choc climatique, lui, agit sur les recoltes de tous les departements.
        disponibilite_locale = float(np.clip(
            0.85
            - 0.30 * ligne['choc_climat']
            - 0.09 * (securite_departement(ligne, 'Artibonite') - 1.0)
            + rng.normal(0, 0.03),
            0.20, 0.92,
        ))
        # Un programme servant 5 000 repas par jour sur 18 sites genere plusieurs
        # dizaines de lignes d'achat par mois. En dessous, la part locale calculee
        # en valeur devient si bruitee qu'elle masque l'effet des chocs.
        n_lignes = int(rng.integers(55, 90))

        for _ in range(n_lignes):
            est_local = rng.random() < disponibilite_locale
            produit = rng.choice(PRODUITS_LOCAUX if est_local else PRODUITS_IMPORTES)
            quantite = float(np.round(rng.gamma(4.0, 220.0), 1))
            prix_base = rng.uniform(55, 130) if est_local else rng.uniform(70, 165)
            prix = prix_base * ligne['indice_prix']
            jour = int(rng.integers(1, 28))

            lignes.append(
                {
                    'date_achat': ligne['mois'].to_period('M').to_timestamp(how='start').replace(day=jour).strftime('%Y-%m-%d'),
                    'produit': produit,
                    'origine': 'Local' if est_local else 'Import',
                    'quantite_kg': quantite,
                    'prix_unitaire_htg': round(prix, 2),
                    'montant_htg': round(prix * quantite, 2),
                    'fournisseur': f'FRN-{rng.integers(1, 40):03d}',
                }
            )

    df = pd.DataFrame(lignes)

    # Erreurs : libelles d'origine heterogenes, montants vides, quantites a 999.
    df['origine'] = [
        rng.choice(['Local', 'local', 'LOCAL', 'Local ']) if v == 'Local'
        else rng.choice(['Import', 'import', 'Importe', 'IMPORT'])
        for v in df['origine']
    ]
    quantites = df['quantite_kg'].to_numpy().astype(object)
    for i in np.flatnonzero(rng.random(len(quantites)) < 0.02):
        quantites[i] = 999
    df['quantite_kg'] = quantites
    df['montant_htg'] = _blank_out(df['montant_htg'].to_numpy().astype(object), 0.03, rng)

    return _ajouter_doublons(df, 0.025, rng)


def generate_coop_sales(ctx: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Montants nominaux en gourdes. Avec 19 à 31 % d'inflation annuelle, la
    croissance nominale surestime largement la réelle ; le déflatage est fait
    en Phase 3."""
    cooperatives = [f'COOP-{d[:3].upper()}-{i:02d}' for d in ('Artibonite', 'Centre', 'Sud') for i in range(1, 5)]
    base = {c: rng.uniform(180_000, 420_000) for c in cooperatives}

    lignes = []
    for _, ligne in ctx.iterrows():
        for coop in cooperatives:
            croissance_reelle = 1.0 + 0.011 * (ligne['mois'].to_period('M').ordinal
                                               - ctx['mois'].iloc[0].to_period('M').ordinal)
            effet_prix = ligne['indice_prix']              # gonflement nominal
            effet_choc = 1.0 - 0.35 * ligne['choc_climat']
            ventes = base[coop] * croissance_reelle * effet_prix * effet_choc * rng.normal(1.0, 0.07)

            lignes.append(
                {
                    'mois': ligne['mois'].strftime('%Y-%m'),
                    'cooperative_id': coop,
                    'nb_membres': int(rng.integers(28, 95)),
                    'ventes_htg': round(float(ventes), 2),
                    'volume_livre_kg': round(float(rng.gamma(5.0, 900.0)), 1),
                }
            )

    df = pd.DataFrame(lignes)
    df['ventes_htg'] = _blank_out(df['ventes_htg'].to_numpy().astype(object), 0.025, rng)
    return _ajouter_doublons(df, 0.02, rng)


def main() -> None:
    rng = np.random.default_rng(RANDOM_SEED)
    DATA_RAW.mkdir(parents=True, exist_ok=True)

    months = build_month_index()
    ctx = build_context(months, rng)

    jeux = {
        RAW_EXTERNAL['ecoles']: generate_schools_master(),
        RAW_EXTERNAL['change']: generate_exchange_rate(ctx, rng),
        RAW_EXTERNAL['inflation']: generate_inflation(ctx),
        RAW_EXTERNAL['securite']: generate_security_incidents(ctx, rng),
        RAW_EXTERNAL['budget']: generate_budget_execution(ctx, rng),
        RAW_EXTERNAL['ipc']: generate_ipc(ctx, rng),
        RAW_KOBO['menages']: generate_households(ctx, rng),
        RAW_KOBO['registres']: generate_school_registers(ctx, rng),
        RAW_KOBO['repas']: generate_meals_served(ctx, rng),
        RAW_KOBO['procurement']: generate_procurement(ctx, rng),
        RAW_KOBO['cooperatives']: generate_coop_sales(ctx, rng),
    }

    print(f'Période simulée : {months[0]:%Y-%m} à {months[-1]:%Y-%m} ({len(months)} mois)')
    print(f'  taux de change réel BRH : {ctx["taux_change"].min():.2f} à '
          f'{ctx["taux_change"].max():.2f} HTG/USD')
    print(f'  inflation IHSI          : {ctx["inflation_%"].min():.1f} à '
          f'{ctx["inflation_%"].max():.1f} % en glissement annuel')
    print(f'  indice des prix         : 100 -> {ctx["indice_prix"].iloc[-1] * 100:.1f}')
    for nom, df in jeux.items():
        chemin = DATA_RAW / nom
        df.to_csv(chemin, index=False, encoding=ENCODING)
        print(f'  {nom:<32} {len(df):>7} lignes  {len(df.columns):>2} colonnes')

    print(f'\nÉcrit dans {DATA_RAW}')


if __name__ == '__main__':
    main()
