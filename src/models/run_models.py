from __future__ import annotations

import pandas as pd

from src.config import DATA_PROC, ENCODING, PROC_FILES
from src.models import forecast_budget, predict_access


def main() -> None:
    DATA_PROC.mkdir(parents=True, exist_ok=True)

    # Les références naïves voyagent à côté de chaque métrique : c'est le seul
    # moyen de voir si le modèle apporte quelque chose.
    table = pd.DataFrame([forecast_budget.main(), predict_access.main()])
    table.to_csv(DATA_PROC / PROC_FILES['performance'], index=False, encoding=ENCODING)
    print(f'\nPerformance des modèles écrite dans {PROC_FILES["performance"]}')


if __name__ == '__main__':
    main()
