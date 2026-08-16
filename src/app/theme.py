from __future__ import annotations

SURFACES = {
    'light': {
        'surface': '#ffffff', 'encre': '#0b0b0b', 'encre_secondaire': '#52514e',
        'encre_attenuee': '#898781', 'grille': '#e1e0d9', 'axe': '#c3c2b7',
        'carte': 'carto-positron',
    },
    'dark': {
        'surface': '#0e1117', 'encre': '#ffffff', 'encre_secondaire': '#c3c2b7',
        'encre_attenuee': '#898781', 'grille': '#2c2c2a', 'axe': '#383835',
        'carte': 'carto-darkmatter',
    },
}

# L'ordre des teintes est un mécanisme de sécurité, validé par mesure d'écart
# perçu sous simulation de daltonisme sur les deux surfaces de l'application.
SERIES = {
    'light': ('#2a78d6', '#eb6834', '#1baf7a', '#eda100',
              '#e87ba4', '#008300', '#4a3aa7', '#e34948'),
    'dark': ('#3987e5', '#d95926', '#199e70', '#c98500',
             '#d55181', '#008300', '#9085e9', '#e66767'),
}

RAMPE_BLEUE = ('#cde2fb', '#9ec5f4', '#6da7ec', '#3987e5', '#256abf', '#184f95', '#0d366b')

# Jetons réservés, jamais thémés. La marque porte le sens là où la couleur ne
# le peut pas.
STATUTS = {
    'Atteint': {'couleur': '#0ca30c', 'marque': '●'},
    'En risque': {'couleur': '#fab219', 'marque': '▲'},
    'Critique': {'couleur': '#d03b3b', 'marque': '■'},
    'Non renseigne': {'couleur': '#898781', 'marque': '✕'},
}


def jetons(mode: str) -> dict:
    return SURFACES.get(mode, SURFACES['light'])


def serie(mode: str, index: int) -> str:
    """L'indice suit l'entité et non son rang courant, sinon filtrer une série
    repeindrait les survivantes."""
    palette = SERIES.get(mode, SERIES['light'])
    return palette[index % len(palette)]


def gabarit(fig, mode: str, hauteur: int = 340, titre_y: str | None = None):
    t = jetons(mode)
    fig.update_layout(
        height=hauteur,
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        font=dict(family='system-ui, -apple-system, "Segoe UI", sans-serif',
                  size=13, color=t['encre_secondaire']),
        # La bande supérieure doit loger le titre puis la légende, l'un
        # au-dessus de l'autre : une marge trop courte les fait se chevaucher,
        # défaut qui ne se voit qu'au rendu.
        margin=dict(l=8, r=24, t=84, b=8),
        hovermode='x unified',
        hoverlabel=dict(bgcolor=t['surface'], bordercolor=t['axe'],
                        font=dict(color=t['encre'], size=12)),
        legend=dict(orientation='h', yanchor='bottom', y=1.03, x=0,
                    bgcolor='rgba(0,0,0,0)', font=dict(color=t['encre_secondaire'])),
        title=dict(font=dict(size=15, color=t['encre']), x=0, xanchor='left',
                   y=0.97, yanchor='top'),
    )
    # Grilles pleines : le tiret se lit comme un seuil.
    fig.update_xaxes(showgrid=False, showline=True, linewidth=1, linecolor=t['axe'],
                     ticks='outside', tickcolor=t['axe'], tickfont=dict(size=11),
                     zeroline=False)
    fig.update_yaxes(showgrid=True, gridwidth=1, gridcolor=t['grille'],
                     showline=False, tickfont=dict(size=11), zeroline=False,
                     title=dict(text=titre_y or '', font=dict(size=12)))
    return fig
