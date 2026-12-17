FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LANG=ja_JP.UTF-8

# Minimal system packages required by WeasyPrint + M PLUS & lightweight fallback fonts
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz-subset0 \
    libgdk-pixbuf-2.0-0 \
    libffi8 \
    shared-mime-info \
    fontconfig \
    fonts-mplus \
    fonts-vlgothic \
    fonts-liberation \
    fonts-dejavu-core \
    && fc-cache -fv \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY styles /app/styles
COPY hooks.py /app/hooks.py
COPY convert.py /app/convert.py
RUN chmod +x /app/convert.py && ln -sf /app/convert.py /usr/local/bin/md2pdf

ENTRYPOINT ["python3", "/app/convert.py"]

