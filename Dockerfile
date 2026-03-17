FROM python:3.13-slim

ARG OCI_EXPLORER_APP_USERNAME=oci
ARG OCI_EXPLORER_APP_PASSWORD=

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OCI_CLI_CONFIG_FILE=/root/.oci/config \
    OCI_CONFIG_FILE=/root/.oci/config \
    OCI_EXPLORER_USERNAME=${OCI_EXPLORER_APP_USERNAME} \
    OCI_EXPLORER_PASSWORD=${OCI_EXPLORER_APP_PASSWORD} \
    OCI_EXPLORER_REGION_PARALLELISM=4 \
    OCI_EXPLORER_DEEP_SERVICE_PARALLELISM=4 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

WORKDIR /app

COPY requirements.txt /app/requirements.txt

RUN python -m pip install --upgrade pip setuptools wheel \
    && python -m pip install -r /app/requirements.txt

COPY . /app

# Docker can only copy files that are part of the build context.
# To bake OCI credentials into the image, copy your host ~/.oci directory
# into the repo as ./.oci before running `docker build`.
RUN mkdir -p /app/report-output/collections /app/report-output/auth /root/.oci \
    && if [ -d /app/.oci ]; then cp -R /app/.oci/. /root/.oci/ && rm -rf /app/.oci; fi \
    && find /root/.oci -type d -exec chmod 700 {} \; \
    && find /root/.oci -type f -exec chmod 600 {} \;

EXPOSE 8501

VOLUME ["/app/report-output"]

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
