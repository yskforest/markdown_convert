FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LANG=ja_JP.UTF-8 \
    PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium

# System dependencies: WeasyPrint + JRE/Graphviz (for latest PlantUML) + Chromium/Node.js (for mermaid-cli) + M PLUS & fallback fonts
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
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
    default-jre-headless \
    graphviz \
    chromium \
    nodejs \
    npm \
    && mkdir -p /opt/plantuml \
    && curl -fsSL -o /opt/plantuml/plantuml.jar https://github.com/plantuml/plantuml/releases/latest/download/plantuml.jar \
    && printf '#!/bin/sh\nexec java -Djava.awt.headless=true -jar /opt/plantuml/plantuml.jar "$@"\n' > /usr/local/bin/plantuml \
    && chmod +x /usr/local/bin/plantuml \
    && fc-cache -fv \
    && apt-get purge -y curl \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

# Install mermaid-cli globally without downloading duplicate Chromium
RUN npm install -g @mermaid-js/mermaid-cli && npm cache clean --force

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY puppeteer-config.json /app/puppeteer-config.json
COPY styles /app/styles
COPY convert.py /app/convert.py
RUN chmod +x /app/convert.py && ln -sf /app/convert.py /usr/local/bin/md2pdf

ENTRYPOINT ["python3", "/app/convert.py"]
