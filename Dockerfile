FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MUSIC_ROOT=/music

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY analyzer.py tempo_analysis.py meter_analysis.py ./
# analyzer.py expects an INI file even when runtime settings come from env vars.
RUN printf '[scan]\nroot = /music\nanalysis_seconds = 600\n\n[postgresql]\nurl =\n\n[logging]\nlevel = INFO\nfile = /logs/analyzer.log\nmax_bytes = 5242880\nbackup_count = 3\n' > config.ini \
    && mkdir -p /logs

VOLUME ["/music", "/logs"]
ENTRYPOINT ["python", "/app/analyzer.py"]
