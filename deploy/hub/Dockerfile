FROM ubuntu:24.04 AS toolchain
ARG TARGETARCH
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    clang-18 lld-18 libc6-dev curl ca-certificates libssl-dev libevent-dev libjson-c-dev libsqlite3-dev libcurl4-openssl-dev python3 \
    && ln -s /usr/bin/clang-18 /usr/local/bin/clang && rm -rf /var/lib/apt/lists/*
RUN set -eu; case "$TARGETARCH" in \
    amd64) arch=x86_64; sha=e17a873659d8efbc8b772a50fdfda5d4caa34918f03d69b7bbc519028aceda94 ;; \
    arm64) arch=arm64; sha=668b100fa33ad18a6ecd06977bf758c0c24eccdcdf2ea8f813d37d83c7f483d9 ;; \
    *) exit 1 ;; esac; \
    curl -fsSL --retry 3 "https://github.com/anomalyco/blood/releases/download/v0.0.24/blood-0.0.24-linux-$arch.tar.gz" -o /tmp/blood.tgz; \
    echo "$sha  /tmp/blood.tgz" | sha256sum --check; \
    mkdir /opt/blood; tar -xzf /tmp/blood.tgz -C /opt/blood; rm /tmp/blood.tgz; \
    ln -s /opt/blood/blood /usr/local/bin/blood; blood --version
WORKDIR /work

FROM toolchain AS builder
COPY workspace.blood ./
COPY scripts/build.py scripts/
COPY src/ src/
COPY tests/blood/ tests/blood/
ARG ROLE=hub
ARG TESTING=0
RUN --network=none if [ "$TESTING" = 1 ]; then python3 scripts/build.py "$ROLE" --testing; else python3 scripts/build.py "$ROLE"; fi

FROM scratch AS binary
COPY --from=builder /out/cendele /cendele

FROM ubuntu:24.04 AS agent-check
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    libcurl4t64 libssl3t64 libjson-c5 && rm -rf /var/lib/apt/lists/* \
    && install -d -o 10501 -g 10501 -m 0700 /var/lib/cendele
COPY --from=builder /out/cendele /usr/local/bin/cendele
USER 10501:10501
ENTRYPOINT ["cendele"]
CMD ["agent", "run"]

FROM ubuntu:24.04 AS runtime
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    libevent-openssl-2.1-7t64 libevent-2.1-7t64 libssl3t64 libsqlite3-0 libjson-c5 \
    && rm -rf /var/lib/apt/lists/* && install -d -o 10500 -g 10500 -m 0700 /data
COPY --from=builder /out/cendele /usr/local/bin/cendele
COPY --from=builder /out/assets /app/assets
USER 10500:10500
EXPOSE 8443
ENTRYPOINT ["cendele"]
CMD ["hub", "serve"]
