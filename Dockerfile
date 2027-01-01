FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 HF_HOME=/models/hf MODEL_CACHE_DIR=
WORKDIR /app

# CPU-only torch keeps the image small; swap the index URL for a CUDA build on GPU hosts.
RUN pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu

# Dependencies first, against an empty package, so editing source or the UI rebuilds in seconds.
COPY pyproject.toml constraints.txt ./
RUN mkdir -p src/ahsr && touch src/ahsr/__init__.py && pip install -c constraints.txt ".[ml]" && rm -rf build src
COPY src ./src
RUN pip install --no-deps --force-reinstall .

COPY data ./data

# Run as an unprivileged user. uid 1000 matches the usual host user, so the bind-mounted ./data
# (where uploaded documents are written) stays writable without chmod gymnastics.
RUN useradd --create-home --uid 1000 app && mkdir -p /models/hf /app/state && chown -R app:app /app /models
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import os,urllib.request as u;u.urlopen('http://127.0.0.1:%s/health' % os.getenv('PORT','8000'), timeout=4)"
# Hosts such as Render choose the port through $PORT.
CMD ["sh", "-c", "exec uvicorn ahsr.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-graceful-shutdown 10"]
