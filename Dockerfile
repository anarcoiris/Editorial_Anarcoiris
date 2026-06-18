# Editorial Anarcoiris — imagen autocontenida (sin manuscritos de usuario)
FROM texlive/texlive:latest

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/editorial

COPY requirements.txt .
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt

COPY scripts ./scripts
COPY project_types ./project_types
COPY prompts ./prompts
COPY bin/anarcoiris /usr/local/bin/anarcoiris

ENV EDITORIAL_HOME=/opt/editorial
ENV EDITORIAL_WORKSPACE=/workspace
ENV PYTHONPATH=/opt/editorial/scripts
ENV OLLAMA_BASE_URL=http://host.docker.internal:11435/v1

WORKDIR /workspace
ENTRYPOINT ["/usr/local/bin/anarcoiris"]
CMD ["help"]
