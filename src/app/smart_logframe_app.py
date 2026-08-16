from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

if str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.app import chargement as ch
from src.app.theme import RAMPE_BLEUE, STATUTS, gabarit, jetons, serie
from src.config import CHOCS_CLIMATIQUES, SEUIL_ALERTE_ACCES

st.set_page_config(page_title='Smart Logframe - Haiti', layout='wide')

PROGRAMME = 'Programme'


def mode_affichage() -> str:
    """Mode courant de Streamlit, pour que les graphiques suivent le theme."""
    try:
        return st.context.theme.type or 'light'
    except Exception:
        return 'light'


MODE = mode_affichage()
T = jetons(MODE)


pret, manquants = ch.pipeline_pret()
if not pret:
    st.title('Smart Logframe')
    st.error("Le pipeline n'a pas encore produit ses sorties. Fichiers manquants : "
             + ', '.join(manquants))
    st.code('python main.py', language='bash')
    st.stop()


logframe = ch.proc('logframe')
indicateurs = ch.proc('indicateurs')
risques = ch.proc('risques')
ecoles = ch.raw('ecoles')

st.title('Logframe intelligent : cantines scolaires')
st.caption(
    "Suivi automatisé du Cadre Logique. Le cadre macroéconomique provient des "
    "publications de la BRH, de l'IHSI, du BINUH et de l'IPC ; les observations "
    "programmatiques sont simulées."
)

mois_disponibles = ch.periode_disponible()
departements = sorted(ecoles['departement'].unique()) if ecoles is not None else []
perimetres = [PROGRAMME] + departements

f1, f2 = st.columns([3, 2])
with f1:
    if len(mois_disponibles) > 1:
        debut, fin = st.select_slider('Période', options=mois_disponibles,
                                      value=(mois_disponibles[0], mois_disponibles[-1]))
    else:
        debut, fin = mois_disponibles[0], mois_disponibles[-1]
with f2:
    perimetre = st.selectbox(
        'Périmètre', options=perimetres,
        help="Les indicateurs sont recalculés sur les totaux du périmètre choisi, "
             "et non déduits de l'agrégat national.",
    )

dept_choisis = departements if perimetre == PROGRAMME else [perimetre]


def dans_periode(table: pd.DataFrame, colonne: str = 'mois') -> pd.DataFrame:
    if table is None or colonne not in table.columns:
        return table
    return table[(table[colonne] >= debut) & (table[colonne] <= fin)]


def dans_perimetre(table: pd.DataFrame) -> pd.DataFrame:
    """Restreint au périmètre choisi, en retombant sur le programme entier pour
    les indicateurs à source centralisée, qui ne se ventilent pas."""
    if table is None or 'perimetre' not in table.columns:
        return table
    retenu = table[table['perimetre'] == perimetre]
    absents = set(table['code']) - set(retenu['code'])
    if not absents:
        return retenu
    complement = table[(table['perimetre'] == PROGRAMME) & table['code'].isin(absents)]
    return pd.concat([retenu, complement], ignore_index=True)


logframe = dans_perimetre(logframe)
indicateurs_p = dans_perimetre(dans_periode(indicateurs))

risques_p = dans_periode(risques)

onglets = st.tabs([
    'Logframe',
    'Contexte et risques',
    'Prediction',
    'Carte operationnelle',
    'Qualite des donnees',
])


with onglets[0]:
    st.subheader(f'État du Cadre Logique, {perimetre}')

    dernier = logframe.copy()
    dernier['statut'] = dernier['statut'].fillna('Non renseigne')

    if perimetre != PROGRAMME:
        centralises = sorted(dernier[dernier['perimetre'] == PROGRAMME]['indicateur'].unique())
        if centralises:
            st.caption(
                "Affichés au niveau du programme entier faute de source ventilable : "
                + ' ; '.join(centralises) + ". Les achats et les décaissements sont "
                "centralisés, aucune ligne ne porte de département."
            )

    comptes = dernier['statut'].value_counts()
    tuiles = st.columns(len(STATUTS))
    for colonne, (nom, jeton) in zip(tuiles, STATUTS.items()):
        with colonne:
            st.markdown(
                f"<div style='line-height:1.25'>"
                f"<span style='color:{jeton['couleur']};font-size:22px'>{jeton['marque']}</span> "
                f"<span style='color:{T['encre_secondaire']};font-size:13px'>{nom}</span><br>"
                f"<span style='color:{T['encre']};font-size:30px;font-weight:600'>"
                f"{int(comptes.get(nom, 0))}</span>"
                f"</div>",
                unsafe_allow_html=True,
            )

    st.markdown('')

    affichage = dernier[['niveau', 'narratif', 'indicateur', 'mois',
                         'valeur', 'cible', 'unite', 'statut', 'source']].copy()
    affichage['Etat'] = affichage['statut'].map(lambda s: f"{STATUTS[s]['marque']}  {s}")
    affichage['Valeur'] = affichage.apply(
        lambda r: f"{r['valeur']:,.1f}".replace(',', ' '), axis=1)
    affichage['Cible'] = affichage.apply(
        lambda r: f"{r['cible']:,.1f}".replace(',', ' '), axis=1)

    st.dataframe(
        affichage[['niveau', 'narratif', 'indicateur', 'mois',
                   'Valeur', 'Cible', 'unite', 'Etat', 'source']]
        .rename(columns={'niveau': 'Niveau', 'narratif': 'Narratif',
                         'indicateur': 'Indicateur', 'mois': 'Mois',
                         'unite': 'Unité', 'Etat': 'État',
                         'source': 'Source de vérification'}),
        hide_index=True, width='stretch',
    )
    st.caption('Chaque état porte une forme distincte en plus de sa couleur : ● atteint, '
               '▲ en risque, ■ critique. La lecture reste possible en niveaux de gris.')

    st.markdown('---')
    st.subheader('Trajectoire')

    codes = (indicateurs_p[['code', 'indicateur', 'niveau']]
             .drop_duplicates().dropna(subset=['indicateur']))
    libelles = {f"{r['niveau']} · {r['indicateur']}": r['code'] for _, r in codes.iterrows()}
    choix = st.selectbox('Indicateur', options=list(libelles.keys()))
    code = libelles[choix]

    serie_ind = indicateurs_p[indicateurs_p['code'] == code].dropna(subset=['valeur'])
    serie_ind = serie_ind.sort_values('mois')

    if serie_ind.empty:
        st.info('Aucune valeur sur la période retenue.')
    else:
        cible = serie_ind['cible'].iloc[-1]
        fig = go.Figure()
        # La cible est un repère, pas une série : trait fin et atténué.
        fig.add_trace(go.Scatter(
            x=serie_ind['mois'], y=serie_ind['cible'], name='Cible',
            mode='lines', line=dict(color=T['encre_attenuee'], width=1),
            hovertemplate='Cible %{y:.1f}<extra></extra>',
        ))
        fig.add_trace(go.Scatter(
            x=serie_ind['mois'], y=serie_ind['valeur'], name='Observe',
            mode='lines+markers',
            line=dict(color=serie(MODE, 0), width=2),
            marker=dict(size=8, color=serie(MODE, 0),
                        line=dict(width=2, color=T['surface'])),
            hovertemplate='%{y:.1f}<extra></extra>',
        ))
        # Étiquette directe sur le dernier point plutôt qu'un nombre partout.
        fig.add_annotation(
            x=serie_ind['mois'].iloc[-1], y=serie_ind['valeur'].iloc[-1],
            text=f" {serie_ind['valeur'].iloc[-1]:.1f}", showarrow=False,
            xanchor='left', font=dict(color=T['encre'], size=12),
        )
        unite = serie_ind['unite'].iloc[-1]
        gabarit(fig, MODE, hauteur=330, titre_y=unite)
        fig.update_layout(title=f"{choix} — cible {cible:.1f} {unite}")
        st.plotly_chart(fig, width='stretch')

        with st.expander('Voir les valeurs'):
            st.dataframe(
                serie_ind[['mois', 'valeur', 'cible', 'ratio_atteinte', 'statut']]
                .rename(columns={'mois': 'Mois', 'valeur': 'Valeur', 'cible': 'Cible',
                                 'ratio_atteinte': 'Part de la cible', 'statut': 'État'}),
                hide_index=True, width='stretch',
            )


with onglets[1]:
    st.subheader('Le risque économique ne passe pas par le change')

    st.markdown(
        "Une intuition répandue attribue l'érosion budgétaire à la dépréciation de la "
        "gourde. Sur la période, les données publiées disent autre chose : la monnaie "
        "est stable, ce sont les prix intérieurs qui montent. Les deux séries sont "
        "ramenées en base 100 au premier mois, sur un axe unique, car superposer deux "
        "échelles verticales fabriquerait une corrélation absente des données."
    )

    if risques_p is not None and not risques_p.empty:
        base_change = risques_p['taux_change_moyen'].iloc[0]
        base_prix = risques_p['indice_prix_base_100'].iloc[0]
        indice = pd.DataFrame({
            'mois': risques_p['mois'],
            'Taux USD/HTG': risques_p['taux_change_moyen'] / base_change * 100,
            'Indice des prix': risques_p['indice_prix_base_100'] / base_prix * 100,
        })

        fig = go.Figure()
        for i, colonne in enumerate(('Taux USD/HTG', 'Indice des prix')):
            fig.add_trace(go.Scatter(
                x=indice['mois'], y=indice[colonne], name=colonne, mode='lines',
                line=dict(color=serie(MODE, i), width=2),
                hovertemplate=colonne + ' %{y:.1f}<extra></extra>',
            ))
            fig.add_annotation(
                x=indice['mois'].iloc[-1], y=indice[colonne].iloc[-1],
                text=f" {indice[colonne].iloc[-1]:.0f}", showarrow=False,
                xanchor='left', font=dict(color=serie(MODE, i), size=12),
            )
        gabarit(fig, MODE, hauteur=320, titre_y='Base 100 au premier mois')
        fig.update_layout(title='Change et prix, en base 100')
        st.plotly_chart(fig, width='stretch')

        c1, c2, c3 = st.columns(3)
        derniere = risques_p.iloc[-1]
        with c1:
            st.metric('Taux USD/HTG', f"{derniere['taux_change_moyen']:.2f}",
                      f"{derniere['variation_change_%']:+.1f} % depuis le début")
        with c2:
            st.metric('Inflation, glissement annuel',
                      f"{derniere['inflation_glissement_annuel_%']:.1f} %")
        with c3:
            st.metric('Niveau des prix',
                      f"{derniere['indice_prix_base_100'] / base_prix * 100:.0f}",
                      'base 100 au premier mois')

        with st.expander('Voir les valeurs'):
            st.dataframe(indice.rename(columns={'mois': 'Mois'}),
                         hide_index=True, width='stretch')

    # --- Insecurite par departement -----------------------------------------
    st.markdown('---')
    st.subheader('Insécurité dans les communes du programme')

    securite = ch.raw('securite')
    if securite is not None and ecoles is not None:
        correspondance = dict(zip(ecoles['departement'].str.upper(), ecoles['departement']))
        securite = securite.copy()
        securite['departement'] = securite['departement'].map(correspondance)
        securite = securite[securite['departement'].isin(dept_choisis)]
        securite = dans_periode(securite)

        par_dept = (securite.groupby(['mois', 'departement'], as_index=False)['nb_incidents']
                            .sum().sort_values('mois'))

        fig = go.Figure()
        for i, dept in enumerate(sorted(par_dept['departement'].unique())):
            bloc = par_dept[par_dept['departement'] == dept]
            fig.add_trace(go.Scatter(
                x=bloc['mois'], y=bloc['nb_incidents'], name=dept, mode='lines',
                line=dict(color=serie(MODE, i), width=2),
                hovertemplate=dept + ' %{y:.0f}<extra></extra>',
            ))
            # À quatre séries, l'étiquette directe devient obligatoire.
            fig.add_annotation(
                x=bloc['mois'].iloc[-1], y=bloc['nb_incidents'].iloc[-1],
                text=f' {dept}', showarrow=False, xanchor='left',
                font=dict(color=serie(MODE, i), size=11),
            )

        # Le choc climatique est un événement daté : il se signale, il ne se
        # devine pas dans la courbe.
        for choc in CHOCS_CLIMATIQUES:
            if debut <= choc['mois'] <= fin:
                fig.add_vline(x=choc['mois'], line_width=1, line_color=T['encre_attenuee'])
                fig.add_annotation(x=choc['mois'], yref='paper', y=1.0,
                                   text=choc['nom'], showarrow=False, xanchor='left',
                                   font=dict(color=T['encre_attenuee'], size=11))

        gabarit(fig, MODE, hauteur=340, titre_y='Incidents par mois')
        fig.update_layout(title='Incidents sécuritaires par département', margin=dict(r=90))
        st.plotly_chart(fig, width='stretch')

        st.caption(
            "Le bilan national de victimes stagne sur la période, mais la violence se "
            "déplace : les homicides de l'Artibonite et du Centre progressent de 210 % "
            "entre janvier-août 2024 et la même période de 2025. Un agrégat national "
            "aurait conclu à une accalmie."
        )

        with st.expander('Voir les valeurs'):
            st.dataframe(
                par_dept.pivot(index='mois', columns='departement', values='nb_incidents'),
                width='stretch',
            )


with onglets[2]:
    if not ch.modeles_prets():
        st.info("Les modèles de la Phase 4 n'ont pas encore tourné.")
        st.code('python main.py', language='bash')
    else:
        prevision = ch.proc('prevision_budget')
        acces = ch.proc('risque_acces')
        performance = ch.proc('performance')

        st.subheader('Consommation budgétaire projetée')

        obs = prevision[prevision['horizon'] == 'observe']
        fut = prevision[prevision['horizon'] == 'prevision']
        budget_total = prevision['budget_total_usd'].iloc[0]

        fig = go.Figure()
        # mode='lines' est indispensable : sans lui Plotly ajoute des marqueurs
        # sur le contour du ruban, qui se rend alors en semis de points.
        if not fut.empty:
            fig.add_trace(go.Scatter(
                x=list(fut['mois']) + list(fut['mois'])[::-1],
                y=list(fut['cumul_borne_haute_usd']) + list(fut['cumul_borne_basse_usd'])[::-1],
                fill='toself', fillcolor='rgba(58,135,229,0.16)', mode='lines',
                line=dict(width=0), name='Intervalle a 80 %', hoverinfo='skip',
            ))
        fig.add_trace(go.Scatter(
            x=obs['mois'], y=obs['cumul_depense_usd'], name='Observe', mode='lines',
            line=dict(color=serie(MODE, 0), width=2),
            hovertemplate='%{y:,.0f} USD<extra></extra>',
        ))
        if not fut.empty:
            raccord = pd.concat([obs.tail(1), fut])
            fig.add_trace(go.Scatter(
                x=raccord['mois'], y=raccord['cumul_depense_usd'], name='Projete',
                mode='lines', line=dict(color=serie(MODE, 0), width=2, dash='dot'),
                hovertemplate='%{y:,.0f} USD<extra></extra>',
            ))
        fig.add_hline(y=budget_total, line_width=1, line_color=T['encre_attenuee'])
        # Étiquette calée à droite : à gauche elle télescope les graduations.
        fig.add_annotation(xref='paper', x=0.99, y=budget_total,
                           text=f'Enveloppe {budget_total:,.0f} USD'.replace(',', ' '),
                           showarrow=False, yshift=11, xanchor='right',
                           font=dict(color=T['encre_attenuee'], size=11))
        # Au-delà de la période financée, la courbe répond à la question du
        # rythme et non plus à celle de la consommation.
        fin_financee = prevision[prevision['dans_periode_financee']]['mois'].max()
        fig.add_vline(x=fin_financee, line_width=1, line_color=T['encre_attenuee'])
        fig.add_annotation(x=fin_financee, yref='paper', y=0.02,
                           text=' fin de période financée', showarrow=False,
                           xanchor='left', font=dict(color=T['encre_attenuee'], size=11))

        gabarit(fig, MODE, hauteur=340, titre_y='Cumul décaissé (USD)')
        fig.update_layout(title='Budget consommé et projection Prophet')
        st.plotly_chart(fig, width='stretch')

        finance = prevision[prevision['dans_periode_financee']].iloc[-1]
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric('Exécution en fin de période financée',
                      f"{finance['taux_execution_projete_%']:.1f} %")
        with c2:
            solde = budget_total - finance['cumul_depense_usd']
            st.metric('Solde non décaissé', f"{solde:,.0f} USD".replace(',', ' '))
        with c3:
            if not fut.empty:
                rythme = fut['depense_prevue_usd'].mean()
                st.metric('Autonomie du solde',
                          f"{solde / rythme:.1f} mois" if rythme > 0 else 'n/a',
                          f"au rythme de {rythme:,.0f} USD/mois".replace(',', ' '))

        st.markdown('---')
        st.subheader('Écoles à surveiller')

        acces_f = acces[acces['departement'].isin(dept_choisis)]
        dernier_mois = acces_f['mois_cible'].max()
        veille = (acces_f[acces_f['mois_cible'] == dernier_mois]
                  .sort_values('proba_interruption', ascending=True))

        if veille.empty:
            st.info('Aucune école dans le périmètre retenu.')
        else:
            fig = go.Figure()
            # Une seule teinte : la longueur porte déjà la magnitude, la recoder
            # en couleur n'apprendrait rien de neuf.
            fig.add_trace(go.Bar(
                x=veille['proba_interruption'], y=veille['commune'], orientation='h',
                marker=dict(color=serie(MODE, 0),
                            line=dict(width=2, color=T['surface'])),
                hovertemplate='%{y} : risque %{x:.2f}<extra></extra>',
            ))
            fig.add_vline(x=SEUIL_ALERTE_ACCES, line_width=1, line_color=T['encre_attenuee'])
            # Dégagement suffisant au-dessus de l'aire de tracé, sans quoi
            # l'étiquette se pose sur la première barre.
            fig.add_annotation(x=SEUIL_ALERTE_ACCES, yref='paper', y=1.0, yshift=18,
                               text=f"Seuil d'alerte {SEUIL_ALERTE_ACCES:.2f}",
                               showarrow=False, xanchor='left',
                               font=dict(color=T['encre_attenuee'], size=11))
            gabarit(fig, MODE, hauteur=max(320, 30 * len(veille)))
            fig.update_layout(title=f"Risque d'interruption pour {dernier_mois}",
                              showlegend=False, hovermode='closest', bargap=0.35)
            fig.update_xaxes(range=[0, 1], showgrid=True, gridcolor=T['grille'],
                             title=dict(text="Probabilité d'au moins une journée perdue",
                                        font=dict(size=12)))
            st.plotly_chart(fig, width='stretch')

            alertes = veille[veille['alerte']].sort_values('proba_interruption', ascending=False)
            if not alertes.empty:
                lignes = ', '.join(
                    f"{r['commune']} ({r['journees_perdues_attendues']:.1f} j)"
                    for _, r in alertes.head(5).iterrows()
                )
                st.warning(
                    f"▲  {len(alertes)} école(s) au-dessus du seuil d'alerte. "
                    f"Journées de service attendues comme perdues : {lignes}. "
                    "Recommandation : adapter les tournées et pré-positionner les stocks."
                )

            with st.expander('Voir les valeurs'):
                st.dataframe(
                    veille.sort_values('proba_interruption', ascending=False)[
                        ['ecole_id', 'commune', 'departement', 'proba_interruption',
                         'journees_perdues_attendues', 'echantillon']]
                    .rename(columns={'ecole_id': 'École', 'commune': 'Commune',
                                     'departement': 'Département',
                                     'proba_interruption': 'Risque',
                                     'journees_perdues_attendues': 'Journées attendues',
                                     'echantillon': 'Échantillon'}),
                    hide_index=True, width='stretch',
                )

        st.markdown('---')
        st.subheader('Ce que valent ces modèles')
        st.markdown(
            "Chaque métrique est publiée à côté de sa référence naïve. Un modèle qui ne "
            "bat pas la simple reconduction de la dernière valeur, ou la propension "
            "historique de chaque école, n'apporte rien et ne mérite pas la confiance "
            "que son affichage inspire."
        )
        st.dataframe(performance, hide_index=True, width='stretch')
        st.caption(
            "Le classifieur ne devance la propension historique par école que de deux "
            "points d'aire sous la courbe. L'essentiel du signal tient à quelle école, "
            "pas à quel mois : le ciblage structurel des sites exposés rapporte plus que "
            "le raffinement de la prédiction mensuelle."
        )


with onglets[3]:
    st.subheader("Écoles ciblées et risque d'accès")

    if ecoles is None:
        st.info('Référentiel des écoles indisponible.')
    else:
        carte = ecoles[ecoles['departement'].isin(dept_choisis)].copy()

        acces = ch.proc('risque_acces')
        if acces is not None and not acces.empty:
            dernier_mois = acces['mois_cible'].max()
            risque = (acces[acces['mois_cible'] == dernier_mois]
                      [['ecole_id', 'proba_interruption', 'journees_perdues_attendues']])
            carte = carte.merge(risque, on='ecole_id', how='left')
        else:
            dernier_mois = None
            carte['proba_interruption'] = None

        fig = go.Figure(go.Scattermap(
            lat=carte['lat'], lon=carte['lon'], mode='markers',
            marker=dict(
                size=[10 + (e / 60) for e in carte['eleves_inscrits']],
                color=carte['proba_interruption'],
                # Rampe d'une seule teinte, claire vers foncée : la couleur code
                # une magnitude continue, jamais une identité.
                colorscale=[[i / (len(RAMPE_BLEUE) - 1), c] for i, c in enumerate(RAMPE_BLEUE)],
                cmin=0, cmax=1,
                colorbar=dict(title='Risque', thickness=12, len=0.7,
                              tickfont=dict(color=T['encre_secondaire'], size=11)),
            ),
            text=carte['nom'],
            customdata=carte[['commune', 'eleves_inscrits', 'proba_interruption']],
            hovertemplate=('<b>%{text}</b><br>%{customdata[0]}<br>'
                           '%{customdata[1]:.0f} eleves<br>'
                           'risque %{customdata[2]:.2f}<extra></extra>'),
        ))
        fig.update_layout(
            map=dict(style=T['carte'], zoom=6.4, center=dict(lat=18.95, lon=-72.6)),
            height=520, margin=dict(l=0, r=0, t=10, b=0),
            paper_bgcolor='rgba(0,0,0,0)',
        )
        st.plotly_chart(fig, width='stretch')
        if dernier_mois:
            st.caption(
                f"Risque d'interruption prédit pour {dernier_mois}. La taille du point "
                "suit l'effectif inscrit, la teinte suit le risque. La carte seule ne "
                "suffit pas à lire une valeur : le tableau ci-dessous porte les mêmes "
                "chiffres."
            )

        st.dataframe(
            carte[['ecole_id', 'nom', 'commune', 'departement', 'eleves_inscrits',
                   'exposition_securite', 'proba_interruption',
                   'journees_perdues_attendues']]
            .sort_values('proba_interruption', ascending=False)
            .rename(columns={'ecole_id': 'École', 'nom': 'Nom', 'commune': 'Commune',
                             'departement': 'Département',
                             'eleves_inscrits': 'Élèves inscrits',
                             'exposition_securite': 'Exposition',
                             'proba_interruption': 'Risque',
                             'journees_perdues_attendues': 'Journées attendues'}),
            hide_index=True, width='stretch',
        )


with onglets[4]:
    st.subheader('Qualité des données collectées')
    st.markdown(
        "En suivi-évaluation, le nombre d'observations écartées et le motif de leur "
        "rejet doivent être justifiables devant le bailleur. Ce journal recense chaque "
        "règle de nettoyage déclenchée par le pipeline."
    )

    qualite = ch.proc('qualite')
    if qualite is None or qualite.empty:
        st.info('Aucun rapport de qualité disponible.')
    else:
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric('Règles déclenchées', f"{len(qualite)}")
        with c2:
            st.metric('Lignes corrigées ou écartées',
                      f"{int(qualite['lignes_touchees'].sum()):,}".replace(',', ' '))
        with c3:
            st.metric('Fichiers concernés', f"{qualite['fichier'].nunique()}")

        par_regle = (qualite.groupby('regle', as_index=False)['lignes_touchees'].sum()
                            .sort_values('lignes_touchees'))
        fig = go.Figure(go.Bar(
            x=par_regle['lignes_touchees'], y=par_regle['regle'], orientation='h',
            marker=dict(color=serie(MODE, 0), line=dict(width=2, color=T['surface'])),
            hovertemplate='%{y} : %{x:.0f} lignes<extra></extra>',
        ))
        gabarit(fig, MODE, hauteur=max(320, 32 * len(par_regle)))
        fig.update_layout(title='Lignes touchées par règle', showlegend=False,
                          hovermode='closest', bargap=0.35)
        fig.update_xaxes(title=dict(text='Lignes', font=dict(size=12)),
                         showgrid=True, gridcolor=T['grille'])
        st.plotly_chart(fig, width='stretch')

        st.dataframe(
            qualite.sort_values('lignes_touchees', ascending=False)
            .rename(columns={'fichier': 'Fichier', 'colonne': 'Colonne',
                             'regle': 'Règle', 'lignes_touchees': 'Lignes touchées'}),
            hide_index=True, width='stretch',
        )

    # Le taux d'exclusion CARI conditionne la lecture de l'indicateur d'IMPACT.
    exclusion = dans_perimetre(indicateurs)
    exclusion = exclusion[exclusion['code'] == 'CARI_INSEC'].dropna(subset=['taux_exclusion_cari_%'])
    if not exclusion.empty:
        st.markdown('---')
        st.subheader('Complétude des modules CARI')
        st.markdown(
            "La classification CARI exige quatre modules complets. Un cycle qui en perd "
            "une part notable publie une valeur portant sur une population qui n'est "
            "plus celle échantillonnée."
        )
        st.dataframe(
            exclusion[['mois', 'n_enquetes', 'n_menages_cari',
                       'taux_exclusion_cari_%', 'valeur']]
            .rename(columns={'mois': 'Cycle', 'n_enquetes': 'Ménages enquêtés',
                             'n_menages_cari': 'Ménages classés',
                             'taux_exclusion_cari_%': "Taux d'exclusion (%)",
                             'valeur': 'Insécurité CARI 3-4 (%)'}),
            hide_index=True, width='stretch',
        )
