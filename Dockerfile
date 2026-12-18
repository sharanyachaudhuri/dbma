# Quote-to-Policy as one container: PostgreSQL 16 + the FastAPI website.
# The demo database is built and the models are trained while the image is built,
# so the running site only starts PostgreSQL and the web server (fits a 512 MB plan).
FROM python:3.12-slim-bookworm

# PostgreSQL 16 from the PostgreSQL apt repository (without its default cluster)
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates gnupg \
 && install -d /usr/share/postgresql-common/pgdg /etc/postgresql-common \
 && curl -fsSo /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc \
 && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
 && echo "create_main_cluster = false" > /etc/postgresql-common/createcluster.conf \
 && apt-get update && apt-get install -y --no-install-recommends postgresql-16 \
 && rm -rf /var/lib/apt/lists/*

# Python packages (the browser-test tools are not needed on the server)
COPY requirements.txt /tmp/requirements.txt
RUN grep -viE "^(playwright|pytest|httpx)" /tmp/requirements.txt > /tmp/req.txt \
 && pip install --no-cache-dir -r /tmp/req.txt

RUN useradd -m app
COPY --chown=app:app . /app
USER app
WORKDIR /app/part4_application
ENV PATH=/usr/lib/postgresql/16/bin:$PATH \
    PGHOST=/tmp PGPORT=5432 PGUSER=postgres PGDATA=/home/app/pgdata \
    DATABASE_URL="postgresql+psycopg://postgres@/insurance_app?host=/tmp&port=5432" \
    OMP_NUM_THREADS=1 PYTHONUNBUFFERED=1

# Build the demo database and train the first models (runs once, at build time)
RUN bash /app/deploy/build_demo.sh

EXPOSE 10000
CMD ["bash", "/app/deploy/start.sh"]
