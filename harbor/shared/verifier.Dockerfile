# Verifier image. Harbor starts it fresh for every trial and copies the agent's
# /work/repo into it. It holds the tests, which the agent's image does not.
#
#   python:3.12-slim @ 2026-08-05, the same digest as the agent's image
FROM python@sha256:646fb0bca3dd3ea1bcc6feb72c17ed16eed6e10cffc732fcc1478bd3e7f02d7b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=UTC \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8

COPY requirements.txt /opt/requirements.txt
RUN pip install --no-deps --require-hashes --root-user-action=ignore \
        -r /opt/requirements.txt

# test.sh runs as root and starts the agent's code as this user, so that the code
# cannot write the reward. The number is unusual on purpose: /logs/verifier can
# belong to a user of the host, whose id must not be the same.
RUN useradd --no-create-home --uid 47111 --shell /usr/sbin/nologin candidate

COPY . /tests/
RUN chmod -R u=rwX,go=rX /tests && chmod +x /tests/test.sh
WORKDIR /
