# The gatekeeper of the online demo (gatekeeper.py, docker-compose.demo.yml): the Python standard library only, no
# packages; runs as nobody
FROM python:3.12-alpine
COPY gatekeeper.py /gatekeeper/gatekeeper.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65534:65534
EXPOSE 8080
ENTRYPOINT ["python3", "-B", "/gatekeeper/gatekeeper.py"]
