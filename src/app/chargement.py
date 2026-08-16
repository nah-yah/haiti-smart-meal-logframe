from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from src.config import DATA_PROC, DATA_RAW, ENCODING, PROC_FILES, RAW_EXTERNAL


@st.cache_data(show_spinner=False)
def _lire(chemin: str) -> pd.DataFrame | None:
    """Le chemin est passé en texte : Path n'est pas hachable pour le cache."""
    return pd.read_csv(chemin, encoding=ENCODING) if Path(chemin).exists() else None


def proc(cle: str) -> pd.DataFrame | None:
    return _lire(str(DATA_PROC / PROC_FILES[cle]))


def raw(cle: str) -> pd.DataFrame | None:
    return _lire(str(DATA_RAW / RAW_EXTERNAL[cle]))


def pipeline_pret() -> tuple[bool, list[str]]:
    manquants = [PROC_FILES[c] for c in ('logframe', 'indicateurs', 'risques')
                 if not (DATA_PROC / PROC_FILES[c]).exists()]
    return not manquants, manquants


def modeles_prets() -> bool:
    return all((DATA_PROC / PROC_FILES[c]).exists()
               for c in ('prevision_budget', 'risque_acces', 'performance'))


def periode_disponible() -> list[str]:
    table = proc('indicateurs')
    return sorted(table['mois'].dropna().unique()) if table is not None else []
