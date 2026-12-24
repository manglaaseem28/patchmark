# Evaluation image. Everything a task may import is installed here at build time;
# containers run without network access, so nothing can be added later.
FROM python:3.13-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --disable-pip-version-check pytest==9.2.0 \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sandbox

COPY runner.py pytest.ini /opt/runner/

USER 10001:10001
WORKDIR /workspace
ENTRYPOINT ["python", "-I", "/opt/runner/runner.py"]
