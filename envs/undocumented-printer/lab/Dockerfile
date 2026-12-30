# The print queue in a container of its own. The agent reaches it at http://lab:8000 and
# cannot see these files.
FROM python@sha256:646fb0bca3dd3ea1bcc6feb72c17ed16eed6e10cffc732fcc1478bd3e7f02d7b
COPY printer.py rules.py server.py /service/
CMD ["python", "-B", "-u", "/service/server.py"]
