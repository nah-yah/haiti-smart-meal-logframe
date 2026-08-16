# Donnees de reference reelles

Ce dossier contient les seules donnees **non simulees** du projet. Elles sont
versionnees avec le code, et non dans `data/`, parce qu'elles ne peuvent pas
etre regenerees hors ligne : elles fixent le cadre macroeconomique reel dans
lequel les donnees programmatiques sont ensuite simulees.

## `brh_taux_change_reel.csv`

Taux de reference journalier USD/HTG publie par la Banque de la Republique
d'Haiti. 394 cotations, du 1er octobre 2024 au 12 aout 2026.

- Source : series officielles par exercice fiscal de la BRH
  - <https://www.brh.ht/wp-content/uploads/Serie-taux-24-25.pdf>
  - <https://www.brh.ht/wp-content/uploads/Serie-taux-25-26.pdf>
- Page de consultation : <https://www.brh.ht/politique-monetaire/evolution-du-taux-de-change/>
- Controle effectue : la moyenne mensuelle recalculee a partir des cotations
  journalieres colle aux moyennes mensuelles (TM) publiees en tete de chaque
  section des PDF, avec un ecart maximal de 0,0215 gourde.

Ce que montre la serie, et qui contredit une intuition repandue : sur la
periode, la gourde **ne se deprecie pas**. Elle evolue entre 130,22 et 131,25,
soit une amplitude de 0,8 %. Le pic historique de 154,93 date d'avril 2023, bien
avant la fenetre couverte ici.

## `ihsi_inflation_reelle.csv`

Points d'ancrage de l'inflation en glissement annuel (IPC general), publies par
l'IHSI et repris dans les notes mensuelles d'inflation de la BRH.

- IHSI, Indice des Prix a la Consommation :
  <https://ihsi.gouv.ht/statistiques/statistiques_economiques/ipc>
- BRH, note mensuelle d'inflation de janvier 2026 :
  <https://www.brh.ht/wp-content/uploads/NOTE-MENSUELLE-DINFLATION-DU-MOIS-DE-JANVIER-2026.pdf>

Seuls les mois effectivement publies figurent dans le fichier. Le simulateur
interpole lineairement entre ces ancres et prolonge la derniere valeur connue,
ce qui est signale par la colonne `source_valeur` du fichier genere.

L'inflation culmine a 31,1 % en aout 2025 puis decelere jusqu'a 18,9 % en juin
2026. C'est elle, et non le taux de change, qui porte le risque economique du
Logframe : un budget libelle en dollars converti a taux stable perd malgre tout
son pouvoir d'achat local a ce rythme.

## `binuh_securite_reelle.csv`

Bilans trimestriels de personnes tuees, publies par le BINUH.

- BINUH, rapports trimestriels sur la situation des droits humains :
  <https://binuh.unmissions.org/>
- Repere annuel 2025 : plus de 5 915 personnes tuees et 2 708 blessees.

Deux trimestres de 2025 sont deduits et non publies tels quels, la colonne
`source_valeur` le signale. Aucun bilan national trimestriel n'a ete trouve
pour 2026 : le niveau du dernier trimestre connu est maintenu, ce qui est une
hypothese et non une mesure.

Le piege de cette serie est qu'elle stagne. Lue seule, elle suggere une
accalmie. Or la violence ne recule pas, elle se deplace : les homicides dans
l'Artibonite et le Centre passent de 419 victimes sur janvier-aout 2024 a 1 303
sur la meme periode de 2025, soit +210 %, et les gangs s'etendent a au moins
cinq des dix departements. C'est cette escalade geographique, encodee dans
`config.ESCALADE_DEPARTEMENTALE`, qui touche les zones du programme.

## `ipc_haiti_reel.csv`

Niveaux nationaux d'insecurite alimentaire aigue publies par la CNSA et l'IPC.

- IPC, analyses pays Haiti : <https://www.ipcinfo.org/ipc-country-analysis/en/?country=HTI>
- Analyse aout 2024 a fevrier 2025 : 5,4 M de personnes, 48 % de la population
- Analyse septembre 2025 a fevrier 2026 : 5,83 M de personnes, 52 %
- Projection mars a juin 2026 : 5,91 M de personnes, 53 %

Seule la dispersion entre communes est simulee, et elle est recentree pour que
la moyenne des communes retombe sur le chiffre national publie.

Cet ordre de grandeur a une consequence directe sur le Cadre Logique : plus d'un
Haitien sur deux est en phase 3 ou plus. Une cible d'IMPACT fixee sous 15 % ne
peut pas etre atteinte a cette echelle. C'est un probleme de conception de la
cible, pas de mesure.

## Chocs climatiques

L'ouragan Melissa touche Haiti le 28 octobre 2025 : 46 morts, 250 000 personnes
affectees, environ 840 000 structures endommagees, 90 000 personnes encore
deplacees un mois apres. Pertes agricoles lourdes sur les bananeraies, le pois
congo, l'igname, les arbres fruitiers, le haricot et le mais, plus des routes
rurales coupees et des semis d'hiver retardes.

Le Sud est de loin le plus touche, ce qui inverse la geographie du risque : les
communes les plus calmes du point de vue securitaire sont celles que le cyclone
frappe le plus fort. La date et la ponderation departementale sont dans
`config.CHOCS_CLIMATIQUES`.

Sources : <https://fews.net/latin-america-and-caribbean/haiti/seasonal-monitor/october-2025-0>
et <https://www.unocha.org/publications/report/haiti/haiti-hurricane-melissa-response-flash-update-situation-report-no-1-1-december-2025-4-february-2026>

## Rafraichir ces donnees

Les PDF de la BRH sont publies par exercice fiscal (octobre a septembre) sous
`Serie-taux-<AA>-<AA>.pdf`. Le format de ligne est
`01-Oct-24 .......... Gdes 131.5149`, et chaque section est precedee d'un entete
`October 2024 TM = 131.2536` qui sert de controle.
