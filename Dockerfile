# InterSystems Supply Chain Orchestrator Community Edition with the Dock Door app and the CrunchCo data
FROM containers.intersystems.com/intersystems/supplychainorchestrator-community:2026.1-1.7.3

USER root
RUN mkdir -p /opt/dock-door && chown irisowner:irisowner /opt/dock-door
USER irisowner

# the CrunchCo data (tools/fetch_dataset.py): the 17 files of the contest snapshot, each checked by its SHA-256; a file
# of dataset/ of the clone with the right SHA-256 is used as it is, any other is downloaded from DATASET_URL (default: the contest template on GitHub)
COPY --chown=irisowner:irisowner tools /opt/dock-door/tools
# dataset/ of the clone if there is one (with the file of sums, the COPY works without it too)
COPY --chown=irisowner:irisowner tools/dataset.sha256 datase[t] /opt/dock-door/dataset/
ARG DATASET_URL=
RUN python3 -B /opt/dock-door/tools/fetch_dataset.py /opt/dock-door

COPY --chown=irisowner:irisowner src /opt/dock-door/src
COPY --chown=irisowner:irisowner data /opt/dock-door/data
COPY --chown=irisowner:irisowner iris.script /tmp/iris.script

# the demo login of the page (1: the page signs in as Sam by itself, 0: it asks); his password is set by ./setup.sh
ARG DEMO_LOGIN=1
# the weather source of the humidity service, an Open-Meteo forecast address (docker-compose.yml: the service weather);
# empty: the saved Open-Meteo answer of data/weather/
ARG WEATHER_URL=

# compile the app into the SC namespace, load the data, build the cubes, deploy KPIs, Sam's user, the web apps and the humidity feed
RUN iris start IRIS \
 && iris session IRIS < /tmp/iris.script \
 && iris stop IRIS quietly
