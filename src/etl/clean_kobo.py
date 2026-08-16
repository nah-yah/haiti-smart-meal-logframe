from __future__ import annotations

import difflib
import unicodedata

import numpy as np
import pandas as pd

from src.config import (
    DATA_PROC, DATA_RAW, DEPARTEMENTS, ENCODING, FCS_DAYS_MAX, FCS_WEIGHTS,
    LCS_STRATEGIES, PROC_FILES, RAW_EXTERNAL, RAW_KOBO, RCSI_WEIGHTS, SCHOOLS,
)

SENTINELLES = (999, 998, 99, 88, 77, -1)
FCS_COLONNES = tuple(f'fcs_{g}' for g in FCS_WEIGHTS)
VRAI = {'oui', 'o', 'yes', 'y', '1', 'true', 'vrai'}
FAUX = {'non', 'n', 'no', '0', 'false', 'faux'}


def consigner(journal: list, fichier: str, colonne: str, regle: str, n: int) -> None:
    """Le nombre d'observations écartées et le motif de leur rejet doivent être
    justifiables devant le bailleur."""
    if n:
        journal.append({'fichier': fichier, 'colonne': colonne, 'regle': regle,
                        'lignes_touchees': int(n)})


def normaliser_texte(serie: pd.Series) -> pd.Series:
    nettoye = serie.astype('string').str.strip()
    return nettoye.replace({'': pd.NA, 'nan': pd.NA, 'NaN': pd.NA, 'NA': pd.NA})


def cle_jointure(valeur) -> str:
    """Clé insensible à la casse, aux accents et aux espaces."""
    decompose = unicodedata.normalize('NFKD', str(valeur))
    return ' '.join(''.join(c for c in decompose if not unicodedata.combining(c)).upper().split())


COMMUNES_REF = {cle_jointure(e['commune']): e['commune'] for e in SCHOOLS}
DEPARTEMENTS_REF = {cle_jointure(d): d for d in DEPARTEMENTS}


def _resoudre(valeur, referentiel: dict):
    """Rapprochement exact puis approché, pour rattraper les lettres avalées
    à la saisie ('Gonaive', 'Artibonit')."""
    if pd.isna(valeur):
        return np.nan
    cle = cle_jointure(valeur)
    if cle in referentiel:
        return referentiel[cle]
    proches = difflib.get_close_matches(cle, referentiel.keys(), n=1, cutoff=0.85)
    return referentiel[proches[0]] if proches else np.nan


def resoudre_commune(valeur):
    return _resoudre(valeur, COMMUNES_REF)


def resoudre_departement(valeur):
    """Sans cette résolution, une lettre finale avalée crée un département
    fantôme. L'erreur reste invisible en agrégé national et n'apparaît qu'au
    moment de ventiler."""
    return _resoudre(valeur, DEPARTEMENTS_REF)


def to_numerique(serie: pd.Series) -> pd.Series:
    """Tolère la virgule décimale, sauf si un point est déjà présent : ce
    serait alors un séparateur de milliers."""
    texte = serie.astype('string').str.strip()
    virgule_seule = texte.str.contains(',', na=False) & ~texte.str.contains(r'\.', na=False)
    return pd.to_numeric(texte.mask(virgule_seule, texte.str.replace(',', '.', regex=False)),
                         errors='coerce')


def neutraliser_sentinelles(serie: pd.Series) -> tuple[pd.Series, int]:
    masque = serie.isin(SENTINELLES)
    return serie.mask(masque), int(masque.sum())


def borner(serie: pd.Series, mini: float, maxi: float) -> tuple[pd.Series, int]:
    masque = serie.notna() & ((serie < mini) | (serie > maxi))
    return serie.mask(masque), int(masque.sum())


def parser_dates(serie: pd.Series) -> pd.Series:
    """ISO d'abord, jour-en-tête sur le reliquat seulement.

    `format='mixed', dayfirst=True` est un piège : pandas devine `%Y-%d-%m` sur
    une chaîne ISO ambiguë, '2026-03-12' devient le 3 décembre. Silencieux, et
    ça déplace les observations de mois."""
    texte = normaliser_texte(serie)
    resultat = pd.to_datetime(texte, format='ISO8601', errors='coerce')
    for fmt in ('%d/%m/%Y %H:%M', '%d/%m/%Y', '%d-%m-%Y'):
        restant = resultat.isna() & texte.notna()
        if not restant.any():
            break
        resultat = resultat.fillna(pd.to_datetime(texte.where(restant), format=fmt, errors='coerce'))
    return resultat


def oui_non_vers_bool(serie: pd.Series) -> pd.Series:
    normalise = normaliser_texte(serie).str.lower()
    return normalise.map(
        lambda v: True if v in VRAI else (False if v in FAUX else pd.NA)
    ).astype('boolean')


def dedoublonner(df: pd.DataFrame, cles: list[str], journal: list, fichier: str,
                 tri: str | None = None) -> pd.DataFrame:
    """Retire les resoumissions, la dernière version faisant foi."""
    avant = len(df)
    if tri:
        df = df.sort_values(tri, na_position='first')
    sortie = df.drop_duplicates(subset=cles, keep='last').reset_index(drop=True)
    consigner(journal, fichier, ' + '.join(cles), 'resoumissions ecartees', avant - len(sortie))
    return sortie


def _lire_brut(nom: str) -> pd.DataFrame:
    return pd.read_csv(DATA_RAW / nom, dtype=str, encoding=ENCODING, keep_default_na=False)


def _nettoyer_jours(df: pd.DataFrame, colonnes, journal: list, fichier: str) -> None:
    """Sentinelles puis bornage sur le rappel de 7 jours, en place."""
    for col in colonnes:
        serie, n_sent = neutraliser_sentinelles(to_numerique(df[col]))
        consigner(journal, fichier, col, 'sentinelles de non-reponse', n_sent)
        serie, n_hors = borner(serie, 0, FCS_DAYS_MAX)
        consigner(journal, fichier, col, f'jours hors bornes 0-{FCS_DAYS_MAX}', n_hors)
        consigner(journal, fichier, col, 'valeurs manquantes', serie.isna().sum())
        df[col] = serie


def clean_households(journal: list) -> pd.DataFrame:
    fichier = RAW_KOBO['menages']
    df = _lire_brut(fichier)

    df['_submission_time'] = parser_dates(df['_submission_time'])
    consigner(journal, fichier, '_submission_time', 'dates illisibles',
              df['_submission_time'].isna().sum())

    for colonne, resoudre in (('commune', resoudre_commune), ('departement', resoudre_departement)):
        brut = normaliser_texte(df[colonne])
        df[colonne] = brut.map(resoudre)
        consigner(journal, fichier, colonne, 'libelles non rattaches au referentiel',
                  (df[colonne].isna() & brut.notna()).sum())
        consigner(journal, fichier, colonne, 'libelles normalises',
                  (brut.notna() & df[colonne].notna() & (brut != df[colonne])).sum())

    df['ecole_rattachement'] = normaliser_texte(df['ecole_rattachement'])
    df['enqueteur'] = normaliser_texte(df['enqueteur'])
    df['enfant_scolarise'] = oui_non_vers_bool(df['enfant_scolarise'])

    _nettoyer_jours(df, FCS_COLONNES, journal, fichier)
    _nettoyer_jours(df, [f'rcsi_{s}' for s in RCSI_WEIGHTS], journal, fichier)

    taille, n_sent = neutraliser_sentinelles(to_numerique(df['taille_menage']))
    consigner(journal, fichier, 'taille_menage', 'sentinelles de non-reponse', n_sent)
    taille, n_hors = borner(taille, 1, 25)
    consigner(journal, fichier, 'taille_menage', 'taille hors bornes 1-25', n_hors)
    df['taille_menage'] = taille

    for colonne in ('depenses_alimentaires_htg', 'depenses_totales_htg'):
        depenses, n_sent = neutraliser_sentinelles(to_numerique(df[colonne]))
        consigner(journal, fichier, colonne, 'sentinelles de non-reponse', n_sent)
        consigner(journal, fichier, colonne, 'valeurs manquantes', depenses.isna().sum())
        df[colonne] = depenses

    # La part alimentaire ne peut pas dépasser le budget du ménage : c'est une
    # incohérence entre deux questions, pas un ménage qui dépense plus qu'il ne
    # dépense.
    incoherentes = (df['depenses_alimentaires_htg'] > df['depenses_totales_htg']).fillna(False)
    consigner(journal, fichier, 'depenses_totales_htg',
              'depense alimentaire superieure a la depense totale', incoherentes.sum())
    df.loc[incoherentes, 'depenses_totales_htg'] = np.nan

    for gravite in LCS_STRATEGIES.values():
        for strategie in gravite:
            colonne = f'lcs_{strategie}'
            df[colonne] = oui_non_vers_bool(df[colonne])
            consigner(journal, fichier, colonne, 'valeurs manquantes', df[colonne].isna().sum())

    df['mois'] = df['_submission_time'].dt.to_period('M').astype(str)
    return dedoublonner(df, ['menage_id'], journal, fichier, tri='_submission_time')


def clean_school_registers(journal: list) -> pd.DataFrame:
    fichier = RAW_KOBO['registres']
    df = _lire_brut(fichier)

    df['mois'] = normaliser_texte(df['mois'])
    df['ecole_id'] = normaliser_texte(df['ecole_id'])
    df['commune'] = normaliser_texte(df['commune']).map(resoudre_commune)
    df['directeur_valide'] = oui_non_vers_bool(df['directeur_valide'])

    for colonne in ('eleves_inscrits', 'jours_classe', 'total_presences'):
        df[colonne] = to_numerique(df[colonne])
    consigner(journal, fichier, 'jours_classe', 'valeurs manquantes',
              df['jours_classe'].isna().sum())

    # Au-delà du maximum théorique, c'est une erreur de saisie et non une
    # performance.
    maximum = df['eleves_inscrits'] * df['jours_classe']
    impossibles = (df['total_presences'] > maximum).fillna(False)
    consigner(journal, fichier, 'total_presences',
              'presences superieures au maximum theorique', impossibles.sum())
    df['total_presences'] = df['total_presences'].mask(impossibles)
    consigner(journal, fichier, 'total_presences', 'valeurs manquantes',
              df['total_presences'].isna().sum())

    df['taux_frequentation_%'] = df['total_presences'] / maximum.replace(0, np.nan) * 100.0
    return dedoublonner(df, ['mois', 'ecole_id'], journal, fichier)


def clean_meals_served(journal: list) -> pd.DataFrame:
    fichier = RAW_KOBO['repas']
    df = _lire_brut(fichier)

    df['date_service'] = parser_dates(df['date_service'])
    df['ecole_id'] = normaliser_texte(df['ecole_id'])
    df['cuisiniere'] = normaliser_texte(df['cuisiniere'])
    df['repas_servis'] = to_numerique(df['repas_servis'])

    negatifs = (df['repas_servis'] < 0).fillna(False)
    consigner(journal, fichier, 'repas_servis', 'valeurs negatives', negatifs.sum())
    df['repas_servis'] = df['repas_servis'].mask(negatifs)

    # 10 % de tolérance au-dessus de l'effectif pour les rations du personnel.
    effectifs = pd.read_csv(DATA_RAW / RAW_EXTERNAL['ecoles'], encoding=ENCODING)
    plafond = df['ecole_id'].map(effectifs.set_index('ecole_id')['eleves_inscrits']) * 1.10
    aberrants = (df['repas_servis'] > plafond).fillna(False)
    consigner(journal, fichier, 'repas_servis', 'repas superieurs a l effectif inscrit',
              aberrants.sum())
    df['repas_servis'] = df['repas_servis'].mask(aberrants)
    consigner(journal, fichier, 'repas_servis', 'valeurs manquantes',
              df['repas_servis'].isna().sum())

    df['mois'] = df['date_service'].dt.to_period('M').astype(str)
    return dedoublonner(df, ['date_service', 'ecole_id'], journal, fichier)


def clean_procurement(journal: list) -> pd.DataFrame:
    fichier = RAW_KOBO['procurement']
    df = _lire_brut(fichier)

    df['date_achat'] = parser_dates(df['date_achat'])
    df['produit'] = normaliser_texte(df['produit'])
    df['fournisseur'] = normaliser_texte(df['fournisseur'])

    def origine_canonique(valeur):
        if pd.isna(valeur):
            return np.nan
        cle = cle_jointure(valeur)
        if cle.startswith('LOCAL'):
            return 'Local'
        return 'Import' if cle.startswith('IMPORT') else np.nan

    brut = normaliser_texte(df['origine'])
    df['origine'] = brut.map(origine_canonique)
    consigner(journal, fichier, 'origine', 'libelles harmonises',
              (brut.notna() & (brut != df['origine'])).sum())
    consigner(journal, fichier, 'origine', 'origine non reconnue',
              (df['origine'].isna() & brut.notna()).sum())

    quantite, n_sent = neutraliser_sentinelles(to_numerique(df['quantite_kg']))
    consigner(journal, fichier, 'quantite_kg', 'sentinelles de non-reponse', n_sent)
    df['quantite_kg'] = quantite
    df['prix_unitaire_htg'] = to_numerique(df['prix_unitaire_htg'])

    # Le montant manquant se reconstitue au lieu d'être jeté : l'information
    # reste présente dans deux autres colonnes.
    montant = to_numerique(df['montant_htg'])
    reconstituable = montant.isna() & df['quantite_kg'].notna() & df['prix_unitaire_htg'].notna()
    consigner(journal, fichier, 'montant_htg', 'montants reconstitues (quantite x prix)',
              reconstituable.sum())
    df['montant_htg'] = montant.mask(reconstituable, df['quantite_kg'] * df['prix_unitaire_htg'])
    consigner(journal, fichier, 'montant_htg', 'valeurs manquantes',
              df['montant_htg'].isna().sum())

    df['mois'] = df['date_achat'].dt.to_period('M').astype(str)
    avant = len(df)
    df = df.drop_duplicates().reset_index(drop=True)
    consigner(journal, fichier, 'ligne complete', 'resoumissions ecartees', avant - len(df))
    return df


def clean_coop_sales(journal: list) -> pd.DataFrame:
    fichier = RAW_KOBO['cooperatives']
    df = _lire_brut(fichier)

    df['mois'] = normaliser_texte(df['mois'])
    df['cooperative_id'] = normaliser_texte(df['cooperative_id'])
    df['nb_membres'] = to_numerique(df['nb_membres'])
    df['volume_livre_kg'] = to_numerique(df['volume_livre_kg'])

    ventes, n_sent = neutraliser_sentinelles(to_numerique(df['ventes_htg']))
    consigner(journal, fichier, 'ventes_htg', 'sentinelles de non-reponse', n_sent)
    consigner(journal, fichier, 'ventes_htg', 'valeurs manquantes', ventes.isna().sum())
    df['ventes_htg'] = ventes

    return dedoublonner(df, ['mois', 'cooperative_id'], journal, fichier)


def main() -> None:
    DATA_PROC.mkdir(parents=True, exist_ok=True)
    journal: list = []

    sorties = {
        PROC_FILES['menages']: clean_households(journal),
        PROC_FILES['registres']: clean_school_registers(journal),
        PROC_FILES['repas']: clean_meals_served(journal),
        PROC_FILES['procurement']: clean_procurement(journal),
        PROC_FILES['cooperatives']: clean_coop_sales(journal),
    }

    print('Nettoyage des sources Kobo')
    for nom, df in sorties.items():
        df.to_csv(DATA_PROC / nom, index=False, encoding=ENCODING)
        print(f'  {nom:<34} {len(df):>7} lignes retenues')

    rapport = pd.DataFrame(journal).sort_values(['fichier', 'colonne']).reset_index(drop=True)
    rapport.to_csv(DATA_PROC / PROC_FILES['qualite'], index=False, encoding=ENCODING)
    print(f'\nRapport de qualité : {len(rapport)} règles déclenchées, '
          f'{rapport["lignes_touchees"].sum()} lignes touchées')


if __name__ == '__main__':
    main()
