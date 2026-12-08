ARG AIRFLOW_BASE_IMAGE=apache/airflow:2.10.5-python3.11
FROM ${AIRFLOW_BASE_IMAGE}

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends default-jre-headless procps \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/dbt_venv \
    && /opt/dbt_venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/dbt_venv/bin/pip install --no-cache-dir "dbt-snowflake==1.12.6" \
    && /opt/dbt_venv/bin/python -m pip check \
    && /opt/dbt_venv/bin/dbt --version \
    && chmod -R a+rX /opt/dbt_venv

ENV JAVA_HOME=/usr/lib/jvm/default-java \
    GEOPULSE_DBT_BIN=/opt/dbt_venv/bin/dbt

USER airflow
COPY requirements-airflow.txt /opt/airflow/requirements-airflow.txt
RUN pip install --no-cache-dir \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt" \
    -r /opt/airflow/requirements-airflow.txt
