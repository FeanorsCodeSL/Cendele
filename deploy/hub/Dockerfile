ARG ROLE=hub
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

FROM toolchain AS curl-builder
RUN sed 's/^Types: deb$/Types: deb-src/;s/^Components: .*$/Components: main/' \
    /etc/apt/sources.list.d/ubuntu.sources > /etc/apt/sources.list.d/curl.sources \
    && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    dpkg-dev make autoconf automake libtool pkg-config \
    && install -d -o _apt /tmp/curl-src && cd /tmp/curl-src && apt-get source curl
RUN --network=none set -eu; cd /tmp/curl-src/curl-*/; \
    if [ ! -x ./configure ]; then autoreconf -fi; fi; \
    CC=clang CFLAGS="-Os -ffunction-sections -fdata-sections -fPIC" ./configure \
    --disable-shared --enable-static --enable-ipv6 --with-openssl --disable-manual --enable-threaded-resolver \
    --without-ca-bundle --without-ca-path --without-brotli --without-nghttp2 --without-zstd \
    --without-libpsl --without-zlib --without-libidn2 --without-libssh2 --disable-ftp --disable-file \
    --disable-ldap --disable-ldaps --disable-rtsp --disable-dict --disable-telnet --disable-tftp \
    --disable-pop3 --disable-imap --disable-smtp --disable-gopher --disable-mqtt --disable-smb \
    --disable-alt-svc --disable-hsts --disable-websockets; \
    make -s -j8 -C lib; \
    mkdir /transport; cp lib/.libs/libcurl.a /transport/libcendele_http.a; \
    cp COPYING /transport/curl-COPYING; dpkg-parsechangelog --show-field Version > /transport/curl-version

FROM toolchain AS driver-headers
RUN set -eu; version=580.196.07; archive="open-gpu-kernel-modules-$version"; \
    curl -fsSL --retry 3 "https://codeload.github.com/NVIDIA/open-gpu-kernel-modules/tar.gz/refs/tags/$version" -o /tmp/nvidia.tgz; \
    echo "3342cfc0e91c7e9c63c1ba24bcb850881068f5cfaf4c7ec45ad954b49c5a14f2  /tmp/nvidia.tgz" | sha256sum --check; \
    mkdir /driver; tar -xzf /tmp/nvidia.tgz -C /driver --strip-components=1 \
        "$archive/src/common/sdk/nvidia/inc" "$archive/src/common/inc" \
        "$archive/src/nvidia/arch/nvalloc/unix/include" "$archive/COPYING"; \
    mkdir /driver/layout1; \
    curl -fsSL --retry 3 "https://raw.githubusercontent.com/NVIDIA/open-gpu-kernel-modules/580.142/src/common/sdk/nvidia/inc/class/cl00de.h" -o /driver/layout1/cl00de.h; \
    echo "135e90e69a01fb7c52b3c3216320aa0e9446707219bbf90c40e48d75afa083bd  /driver/layout1/cl00de.h" | sha256sum --check

FROM toolchain AS hub-sdk
FROM toolchain AS measure-sdk
FROM toolchain AS agent-sdk
COPY --from=curl-builder /transport /transport
COPY --from=driver-headers /driver /driver

FROM ${ROLE}-sdk AS builder
COPY workspace.blood ./
COPY scripts/build.py scripts/
COPY src/ src/
COPY tests/blood/ tests/blood/
ARG ROLE=hub
ARG TESTING=0
RUN --network=none if [ "$TESTING" = 1 ]; then python3 scripts/build.py "$ROLE" --testing; else python3 scripts/build.py "$ROLE"; fi

FROM scratch AS binary
COPY --from=builder /out/ /

FROM ubuntu:24.04 AS measure-check
COPY --from=builder /out/cendele /usr/local/bin/cendele
USER 10502:10502
ENTRYPOINT ["cendele"]

FROM ubuntu:24.04 AS agent-check
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    libssl3t64 libjson-c5 && rm -rf /var/lib/apt/lists/* \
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
ENV MALLOC_MMAP_THRESHOLD_=1048576
USER 10500:10500
EXPOSE 8443
ENTRYPOINT ["cendele"]
CMD ["hub", "serve"]
