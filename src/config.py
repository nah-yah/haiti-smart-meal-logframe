from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / 'data' / 'raw'
DATA_PROC = ROOT / 'data' / 'processed'
DATA_REF = ROOT / 'src' / 'data_simulation' / 'reference'

ENCODING = 'utf-8'
RANDOM_SEED = 42

# L'horizon simulé n'est pas choisi : il suit la couverture de la série de taux
# de la BRH. Rafraîchir ce CSV étend automatiquement la période.
REF_FILES = {
    'change': 'brh_taux_change_reel.csv',
    'inflation': 'ihsi_inflation_reelle.csv',
    'securite': 'binuh_securite_reelle.csv',
    'ipc': 'ipc_haiti_reel.csv',
}

RAW_KOBO = {
    'menages': 'kobo_households.csv',
    'registres': 'kobo_school_registers.csv',
    'repas': 'kobo_meals_served.csv',
    'procurement': 'kobo_procurement.csv',
    'cooperatives': 'kobo_coop_sales.csv',
}

RAW_EXTERNAL = {
    'ecoles': 'schools_master.csv',
    'change': 'brh_exchange_rate.csv',
    'inflation': 'ihsi_inflation.csv',
    'securite': 'security_incidents.csv',
    'budget': 'finance_budget_execution.csv',
    'ipc': 'ipc_classification.csv',
}

PROC_FILES = {
    'menages': 'kobo_households_clean.csv',
    'registres': 'school_registers_clean.csv',
    'repas': 'meals_served_clean.csv',
    'procurement': 'procurement_clean.csv',
    'cooperatives': 'coop_sales_clean.csv',
    'qualite': 'data_quality_report.csv',
    'indicateurs': 'indicators_monthly.csv',
    'logframe': 'logframe_latest.csv',
    'risques': 'risk_factors_monthly.csv',
    'prevision_budget': 'forecast_budget.csv',
    'risque_acces': 'risk_school_access.csv',
    'performance': 'model_performance.csv',
}

# --- Cibles du Logframe ------------------------------------------------------
# Trois cibles ont été révisées, chacune inatteignable dès le premier mois :
#   CARI_INSEC   remplace un indicateur IPC communal non attribuable au
#                programme ; mesuré sur les ménages bénéficiaires, base 53,9 %.
#   FCS_COVERAGE 75 % demandait +22 points sur une base de 52,7 % en contexte
#                dégradé ; 60 % en demande +7,3.
#   MEALS        inchangée : c'était le portefeuille scolaire qui était sous-
#                dimensionné, pas la cible.
TARGETS = {
    'CARI_INSEC': 45.0,     # IMPACT    : % ménages bénéficiaires en CARI 3-4
    'RETENTION': 85.0,      # EFFET 1   : taux de fréquentation (%)
    'FCS': 42.0,            # EFFET 2   : seuil FCS par ménage
    'FCS_COVERAGE': 60.0,   # EFFET 2   : % de ménages atteignant ce seuil
    'COOP_GROWTH': 20.0,    # EFFET 3   : croissance réelle du revenu (%)
    'MEALS': 5000,          # EXTRANT 1 : repas servis par jour
    'LOCAL_RATIO': 70.0,    # EXTRANT 2 : ratio achat local (%)
    'BUDGET_EXEC': 75.0,    # ACTIVITÉS : exécution budgétaire (%) au mois 9
}

LOWER_IS_BETTER = frozenset({'CARI_INSEC'})
THRESHOLDS = {'WARN': 0.85, 'CRIT': 0.70}

# 85 dollars par enfant et par an sur 23 mois pour 5 878 enfants. Calibré sur
# les achats du PAM en Haïti, environ 36 dollars par élève et par an en denrées
# locales seules, doublés pour couvrir importations, transport, cuisinières,
# équipement et suivi.
BUDGET_TOTAL_USD = 957_000.0

# --- FCS (méthodologie PAM) --------------------------------------------------
FCS_WEIGHTS = {
    'cereales': 2.0, 'legumineuses': 3.0, 'legumes': 1.0, 'fruits': 1.0,
    'proteines_animales': 4.0, 'lait': 4.0, 'sucre': 0.5, 'huile': 0.5,
}
FCS_DAYS_MAX = 7

# Seuils ajustés, et non les seuils standard 21 / 35. Le PAM les relève à 28 et
# 42 là où huile et sucre sont consommés quasi quotidiennement par presque tous
# les ménages : ces deux groupes gonflent le score sans rien dire du régime.
# C'est le cas d'Haïti, et cela valide le seuil de 42 retenu par le Logframe.
FCS_POOR_MAX = 28.0
FCS_BORDERLINE_MAX = 42.0

# --- CARI --------------------------------------------------------------------
# Classification standard du PAM. Elle croise le statut courant (FCS corrigé par
# le rCSI) et la capacité d'adaptation (part alimentaire du budget et stratégies
# de survie). C'est l'indicateur d'IMPACT : mesuré sur les ménages bénéficiaires
# eux-mêmes, donc attribuable au programme, contrairement à l'IPC communal.
RCSI_WEIGHTS = {
    'aliments_moins_preferes': 1.0,
    'emprunt_nourriture': 2.0,
    'reduction_portions': 1.0,
    'restriction_adultes': 3.0,
    'reduction_nombre_repas': 1.0,
}
RCSI_SEUIL_STRESS = 4.0

LCS_STRATEGIES = {
    'stress': ('vente_biens_menage', 'depense_epargne', 'emprunt_argent'),
    'crise': ('vente_biens_productifs', 'retrait_enfants_ecole', 'reduction_depenses_sante'),
    'urgence': ('vente_terre_maison', 'mendicite', 'activites_illegales'),
}
LCS_SCORES = {'aucune': 1, 'stress': 2, 'crise': 3, 'urgence': 4}
FES_SEUILS = ((50.0, 1), (65.0, 2), (75.0, 3))  # au-delà : 4
CARI_INSECURITE = (3, 4)

# --- Géographie --------------------------------------------------------------
DEPARTEMENTS = ('Artibonite', 'Ouest', 'Centre', 'Sud')

# Les effectifs totalisent 5 878 élèves : calé pour que la cible de 5 000 repas
# reste atteignable à taux de présence normal. L'exposition suit la géographie
# réelle de la violence (zone métropolitaine sous contrôle des gangs, escalade
# dans l'Artibonite et le Centre, Sud épargné mais exposé aux cyclones).
SCHOOLS = (
    {'ecole_id': 'ART-01', 'nom': 'EN Gonaïves',           'commune': 'Gonaives',           'departement': 'Artibonite', 'lat': 19.4500, 'lon': -72.6833, 'eleves_inscrits': 391, 'exposition_securite': 'elevee'},
    {'ecole_id': 'ART-02', 'nom': 'EN Saint-Marc',         'commune': 'Saint-Marc',         'departement': 'Artibonite', 'lat': 19.1080, 'lon': -72.6939, 'eleves_inscrits': 357, 'exposition_securite': 'moyenne'},
    {'ecole_id': 'ART-03', 'nom': 'EN Dessalines',         'commune': 'Dessalines',         'departement': 'Artibonite', 'lat': 19.2500, 'lon': -72.5167, 'eleves_inscrits': 305, 'exposition_securite': 'elevee'},
    {'ecole_id': 'ART-04', 'nom': 'EN Gros-Morne',         'commune': 'Gros-Morne',         'departement': 'Artibonite', 'lat': 19.6667, 'lon': -72.6833, 'eleves_inscrits': 276, 'exposition_securite': 'moyenne'},
    {'ecole_id': 'ART-05', 'nom': 'EN Verrettes',          'commune': 'Verrettes',          'departement': 'Artibonite', 'lat': 19.0500, 'lon': -72.4667, 'eleves_inscrits': 293, 'exposition_securite': 'elevee'},
    {'ecole_id': 'OUE-01', 'nom': 'EN Port-au-Prince',     'commune': 'Port-au-Prince',     'departement': 'Ouest',      'lat': 18.5392, 'lon': -72.3350, 'eleves_inscrits': 483, 'exposition_securite': 'critique'},
    {'ecole_id': 'OUE-02', 'nom': 'EN Croix-des-Bouquets', 'commune': 'Croix-des-Bouquets', 'departement': 'Ouest',      'lat': 18.5757, 'lon': -72.2261, 'eleves_inscrits': 420, 'exposition_securite': 'critique'},
    {'ecole_id': 'OUE-03', 'nom': 'EN Léogâne',            'commune': 'Leogane',            'departement': 'Ouest',      'lat': 18.5111, 'lon': -72.6339, 'eleves_inscrits': 345, 'exposition_securite': 'moyenne'},
    {'ecole_id': 'OUE-04', 'nom': 'EN Petit-Goâve',        'commune': 'Petit-Goave',        'departement': 'Ouest',      'lat': 18.4314, 'lon': -72.8664, 'eleves_inscrits': 322, 'exposition_securite': 'moyenne'},
    {'ecole_id': 'OUE-05', 'nom': 'EN Arcahaie',           'commune': 'Arcahaie',           'departement': 'Ouest',      'lat': 18.7667, 'lon': -72.5167, 'eleves_inscrits': 305, 'exposition_securite': 'elevee'},
    {'ecole_id': 'CEN-01', 'nom': 'EN Hinche',             'commune': 'Hinche',             'departement': 'Centre',     'lat': 19.1500, 'lon': -72.0167, 'eleves_inscrits': 334, 'exposition_securite': 'moyenne'},
    {'ecole_id': 'CEN-02', 'nom': 'EN Mirebalais',         'commune': 'Mirebalais',         'departement': 'Centre',     'lat': 18.8333, 'lon': -72.1000, 'eleves_inscrits': 316, 'exposition_securite': 'elevee'},
    {'ecole_id': 'CEN-03', 'nom': 'EN Lascahobas',         'commune': 'Lascahobas',         'departement': 'Centre',     'lat': 18.8333, 'lon': -71.9333, 'eleves_inscrits': 265, 'exposition_securite': 'moyenne'},
    {'ecole_id': 'CEN-04', 'nom': 'EN Cerca-la-Source',    'commune': 'Cerca-la-Source',    'departement': 'Centre',     'lat': 19.1667, 'lon': -71.7500, 'eleves_inscrits': 247, 'exposition_securite': 'faible'},
    {'ecole_id': 'SUD-01', 'nom': 'EN Les Cayes',          'commune': 'Les Cayes',          'departement': 'Sud',        'lat': 18.2000, 'lon': -73.7500, 'eleves_inscrits': 385, 'exposition_securite': 'faible'},
    {'ecole_id': 'SUD-02', 'nom': 'EN Camp-Perrin',        'commune': 'Camp-Perrin',        'departement': 'Sud',        'lat': 18.3167, 'lon': -73.8833, 'eleves_inscrits': 282, 'exposition_securite': 'faible'},
    {'ecole_id': 'SUD-03', 'nom': 'EN Aquin',              'commune': 'Aquin',              'departement': 'Sud',        'lat': 18.2833, 'lon': -73.4000, 'eleves_inscrits': 299, 'exposition_securite': 'faible'},
    {'ecole_id': 'SUD-04', 'nom': 'EN Port-Salut',         'commune': 'Port-Salut',         'departement': 'Sud',        'lat': 18.0833, 'lon': -73.9167, 'eleves_inscrits': 253, 'exposition_securite': 'faible'},
)

EXPOSITION_SECURITE = {'faible': 0.25, 'moyenne': 0.55, 'elevee': 0.85, 'critique': 1.0}

# Le bilan national de victimes stagne mais la violence se déplace : +210 %
# d'homicides dans l'Artibonite et le Centre entre janvier-août 2024 et 2025.
# Lire le seul chiffre national conclurait à une accalmie.
ESCALADE_DEPARTEMENTALE = {'Artibonite': 3.10, 'Centre': 3.10, 'Ouest': 1.15, 'Sud': 1.00}
ESCALADE_MOIS_PLEIN = '2025-08'

# Ouragan Melissa, 28 octobre 2025. Le Sud est le plus touché, ce qui inverse la
# géographie du risque : les communes les plus calmes côté sécurité sont celles
# que le cyclone frappe le plus fort.
CHOCS_CLIMATIQUES = (
    {
        'mois': '2025-10',
        'nom': 'Ouragan Melissa',
        'remanence': (1.0, 0.6, 0.3),
        'departements': {'Sud': 1.0, 'Ouest': 0.45, 'Artibonite': 0.15, 'Centre': 0.15},
    },
)

# --- Modélisation prédictive -------------------------------------------------
# Découpage chronologique et jamais aléatoire : mélanger les dates reviendrait à
# entraîner sur l'avenir pour prédire le passé.
PART_TEST = 0.25
HORIZON_PREVISION = 6

# Seuil bas à dessein : rater une fermeture coûte une livraison perdue et des
# enfants sans repas, une fausse alerte coûte une vérification téléphonique.
SEUIL_ALERTE_ACCES = 0.30
