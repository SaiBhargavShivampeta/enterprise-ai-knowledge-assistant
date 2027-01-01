FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
WORKDIR /srv/backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt backend/requirements-linux-amd64.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements-linux-amd64.lock && pip check && useradd -u 10001 -M app && mkdir data && chown app data
COPY backend/app app
COPY --from=web /web/dist /srv/frontend/dist
USER 10001
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--no-access-log","--no-proxy-headers","--limit-concurrency","32"]
