# Image til Subscribor. Byg og kør:
#   docker build -t subscribor .
#   docker run -p 8501:8501 subscribor
FROM python:3.12-slim

# Hent uv fra det officielle image, i stedet for at installere det med pip.
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv

WORKDIR /app

# Brug containerens egen Python, og download ikke en anden.
ENV UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# Afhængighederne først: så genbruger Docker dette lag, når kun koden ændrer sig.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY .streamlit ./.streamlit
COPY app.py ./
COPY subscribor ./subscribor
COPY sample_data ./sample_data

# Kør ikke som root i production.
RUN useradd --create-home appuser
USER appuser

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8501

# Streamlit har et indbygget health-endpoint, som Docker kan tjekke.
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
