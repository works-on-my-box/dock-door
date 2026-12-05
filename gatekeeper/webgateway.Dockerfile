# The web gateway of a seat of the online demo (docker-compose.demo.yml): the InterSystems Web Gateway of
# docker-compose.yml with its configuration (webgateway/CSP.conf, webgateway/CSP.ini) in the image, running as www-data
# instead of root. Its files are www-data's, so it starts without any capability; port 80 needs only the sysctl
# net.ipv4.ip_unprivileged_port_start=0 of the container. Build context: the repository.
FROM containers.intersystems.com/intersystems/webgateway:2026.1
USER root
COPY webgateway/CSP.conf webgateway/CSP.ini /webgateway-config/
RUN mkdir -p /var/run/apache2 /var/lock/apache2 /webgateway-shared/durable /opt/webgateway/bin/temp \
 && chown -R www-data:www-data /opt/webgateway /etc/apache2 /var/log/apache2 /var/run/apache2 /var/lock/apache2 \
    /webgateway-shared /webgateway-config
ENV ISC_DATA_DIRECTORY=/webgateway-shared/durable \
    ISC_CSP_CONF_FILE=/webgateway-config/CSP.conf \
    ISC_CSP_INI_FILE=/webgateway-config/CSP.ini
USER www-data
