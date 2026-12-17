FROM alpine:latest

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LANG=ja_JP.UTF-8 \
    PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium

# Minimal explicit OSS list; Python, JRE, Pango/Cairo, Node.js, and DejaVu are pulled automatically
RUN apk add --no-cache \
    weasyprint \
    py3-markdown-it-py \
    py3-mdit-py-plugins \
    py3-pygments \
    py3-yaml \
    plantuml \
    graphviz \
    chromium \
    npm \
    font-ipaex \
    && npm install -g @mermaid-js/mermaid-cli \
    && npm cache clean --force \
    && fc-cache -fv

WORKDIR /app

COPY puppeteer-config.json /app/puppeteer-config.json
COPY styles /app/styles
COPY convert.py /app/convert.py
RUN chmod +x /app/convert.py && ln -sf /app/convert.py /usr/local/bin/md2pdf

ENTRYPOINT ["python3", "/app/convert.py"]
