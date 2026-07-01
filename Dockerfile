FROM docker.io/library/python:3.13.9-alpine AS base

ENV HOST=0.0.0.0
ENV PORT=5000
ENV WORKERS=8

# Don't write .pyc to disk
ENV PYTHONDONTWRITEBYTECODE=1
# Force stdout and stderr streams to be unbuffered
ENV PYTHONUNBUFFERED=1

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ADD . /usr/src/app
WORKDIR /usr/src/app
RUN uv sync --locked

CMD ["/usr/src/app/entrypoint.sh"]