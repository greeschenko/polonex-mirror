FROM python:3.9-slim as prod_base

ENV PYTHONUNBUFFERED True
WORKDIR /mirror-clients
ARG twine_username=unknown
ARG twine_password=unknown
COPY Pipfile  .
COPY Pipfile.lock .
RUN apt update \
    && apt install -y gcc \
    && rm -fr /var/lib/apt/lists/* /tmp/* /var/tmp/* \
    && pip install --no-cache-dir --upgrade pipenv \
    && pipenv install --system --deploy
COPY src/ ./

FROM prod_base as prod
COPY src/ .
ARG version=unknown

FROM prod as test
COPY .flake8 /.flake8
COPY .mypy.ini /.mypy.ini
RUN pipenv install --dev --system --deploy
COPY test ./test
ARG version=unknown

FROM prod
ENTRYPOINT ["python", "-m", "mirror_clients.sync_session"]
