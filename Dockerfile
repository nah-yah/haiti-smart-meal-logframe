# Image du pipeline et du tableau de bord Smart Logframe.
#
# Construction en deux etapes : la premiere compile les dependances en roues,
# la seconde n'embarque que le resultat. Le compilateur et les en-tetes de
# developpement, necessaires seulement a l'installation, ne se retrouvent pas
# dans l'image finale.

# ---------------------------------------------------------------------------
# Etape 1 : dependances
# ---------------------------------------------------------------------------
FROM python:3.14-slim AS dependances

# Prophet s'appuie sur cmdstanpy, qui reclame une chaine de compilation.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip wheel --no-cache-dir --wheel-dir /build/roues -r requirements.txt

# ---------------------------------------------------------------------------
# Etape 2 : image d'execution
# ---------------------------------------------------------------------------
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    # Streamlit ecrit sa configuration et ses statistiques dans le repertoire
    # personnel ; sans HOME defini, un utilisateur non privilegie echoue.
    HOME=/app

WORKDIR /app

COPY --from=dependances /build/roues /roues
COPY requirements.txt .
RUN pip install --no-cache-dir --no-index --find-links=/roues -r requirements.txt \
    && rm -rf /roues

COPY src/ ./src/
COPY main.py ./

# Les donnees ne sont pas copiees : data/ est gitignore et la simulation est
# semee, donc le conteneur regenere lui-meme un jeu identique. Le repertoire
# est cree ici pour qu'un montage de volume ne le fasse pas apparaitre en
# propriete de root.
RUN mkdir -p data/raw data/processed \
    && useradd --create-home --uid 10001 meal \
    && chown -R meal:meal /app
USER meal

EXPOSE 8501

# Le point de sante de Streamlit sert aussi bien a l'orchestrateur qu'au
# diagnostic manuel.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=4).status == 200 else 1)"

# Par defaut le conteneur sert le tableau de bord. Le pipeline se lance en
# remplacant la commande :
#   docker run --rm smart-logframe python main.py
CMD ["streamlit", "run", "src/app/smart_logframe_app.py", \
     "--server.address=0.0.0.0", \
     "--server.port=8501", \
     "--server.headless=true", \
     "--browser.gatherUsageStats=false"]
