# syntax=docker/dockerfile:1
FROM python@sha256:646fb0bca3dd3ea1bcc6feb72c17ed16eed6e10cffc732fcc1478bd3e7f02d7b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=UTC \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8

RUN useradd --create-home --uid 1000 --shell /bin/bash agent

COPY --chown=agent:agent repo/ /work/repo/

WORKDIR /work/repo
USER agent

CMD ["python"]
