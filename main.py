from __future__ import annotations

import argparse
import sys

from src.config import DATA_PROC, DATA_RAW
from src.data_simulation import generate_raw_data
from src.etl import calculate_indicators, clean_kobo
from src.models import run_models


def _titre(texte: str) -> None:
    print(f'\n{"=" * 72}\n{texte}\n{"=" * 72}')


def main() -> int:
    parser = argparse.ArgumentParser(description='Pipeline MEAL Smart Logframe')
    parser.add_argument('--skip-simulation', action='store_true',
                        help='conserve les CSV bruts existants dans data/raw/')
    parser.add_argument('--skip-models', action='store_true',
                        help="s'arrête après le calcul des indicateurs")
    args = parser.parse_args()

    if args.skip_simulation:
        if not any(DATA_RAW.glob('*.csv')):
            print(f'Aucun CSV brut dans {DATA_RAW}. Relancez sans --skip-simulation.',
                  file=sys.stderr)
            return 1
    else:
        _titre('PHASE 2 : simulation des données brutes')
        generate_raw_data.main()

    _titre('PHASE 3a : nettoyage des sources Kobo')
    clean_kobo.main()

    _titre('PHASE 3b : calcul des indicateurs du Logframe')
    calculate_indicators.main()

    if not args.skip_models:
        _titre('PHASE 4 : modélisation prédictive')
        run_models.main()

    print(f'\nPipeline terminé. Sorties disponibles dans {DATA_PROC}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
