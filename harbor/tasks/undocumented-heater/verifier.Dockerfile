# Verifier image. Harbor starts it fresh for every trial and copies the agent's
# /work/repo and the controller's record of the rounds into it.
#
#   python:3.12-slim @ 2026-08-05, the same digest as the agent's image
FROM python@sha256:646fb0bca3dd3ea1bcc6feb72c17ed16eed6e10cffc732fcc1478bd3e7f02d7b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=UTC \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8 \
    LAB=/tests/lab \
    ROUNDS=/lablog/rounds.jsonl

# test.sh runs as root and starts the agent's program as this user. The number is unusual
# on purpose: /logs/verifier can belong to a user of the host, whose id must not be the same.
RUN useradd --no-create-home --uid 47111 --shell /usr/sbin/nologin candidate

# For root only: the controller's code and the judge hold the answers.
COPY . /tests/
RUN chmod -R u=rwX,go= /tests
WORKDIR /
