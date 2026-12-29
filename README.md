# Cendelë

**A DGX Spark dashboard under 10 MiB per Spark.**

Watch your DGX Spark cluster from one private dashboard without stealing unified memory or CPU from your models. Built in [Blood](https://github.com/anomalyco/blood), Cendelë compiles down to compact ~1 MiB native binaries — one Dockerized Hub and one read-only agent per Spark — instead of a heavy stack of exporters, time-series databases and managed runtimes. Spot the exact second a model slows down and compare GPU activity, memory stalls, KV cache and RDMA traffic across every Spark, however many browser tabs you open.

![Cluster overview showing three DGX Sparks and a selected slowdown on the 15-minute timeline](docs/images/overview.png)

## Why Cendelë

On a DGX Spark, the CPU and GPU share one unified memory pool, so every megabyte spent on monitoring competes directly with model weights and KV cache. General-purpose dashboards usually pair separate GPU and host exporters with a time-series database, a query server, a reverse proxy and a heavy web bundle. Cendelë replaces that whole stack with small native executables built in [Blood](https://github.com/anomalyco/blood):

- **Minimal memory and CPU footprint.** Compiling with Blood avoids managed runtimes and garbage-collected servers, keeping the Hub and agent executables around 1 MiB each. Each Spark agent is built against strict overhead targets — under 10 MiB resident memory, under 0.5% of one CPU core and under 5 KiB/s on the wire — and an empty Hub targets under 30 MiB.
- **Direct GPU telemetry without NVML or CUDA.** On DGX Spark with driver 580.196.07, the agent reads GPU counters straight from NVIDIA’s read-only shared telemetry page instead of loading NVML or CUDA, which alone uses more memory than the entire agent budget.
- **One container, no database or reverse proxy.** The Hub runs in a single Docker container serving HTTPS directly with server-rendered HTML, inline SVG charts and lightweight browser scripts (~108 KiB of static assets). It holds the rolling 15-minute timeline in memory rather than writing continuous telemetry to disk, and each Spark sends one reading per second regardless of how many browser tabs are open.
- **Locked down by default.** The agent opens no listening ports and runs under a dedicated unprivileged systemd service with strict filesystem and syscall restrictions. The Hub runs as a read-only container with all Linux capabilities dropped.
- **Built-in overhead verification.** Rather than taking low overhead on faith, Cendelë includes an offline comparison tool (`cendele measure compare`) to verify whether monitoring measurably changes generation speed or first-token latency on your own hardware.

## Start the Hub

Run the Hub in Docker on a DGX Spark, Linux host, TrueNAS, macOS, or Windows machine with Docker Compose and a private IP address or DNS name that stays the same. The prebuilt multi-architecture image (`ghcr.io/feanorscodesl/cendele-hub`) runs on both `amd64` and `arm64` without cloning the repository or compiling locally.

### Linux, DGX Spark, TrueNAS, and macOS

Download the installer and `SHA256SUMS` from a release (replacing `vX.Y.Z` with the release tag and `192.168.1.30` with your Hub’s address), verify the script checksum (or verify provenance with `gh attestation verify install-hub.sh --repo FeanorsCodeSL/Cendele`), and run it:

```sh
curl -fsSLO "https://github.com/FeanorsCodeSL/Cendele/releases/download/vX.Y.Z/install-hub.sh"
curl -fsSLO "https://github.com/FeanorsCodeSL/Cendele/releases/download/vX.Y.Z/SHA256SUMS"
sha256sum --ignore-missing -c SHA256SUMS
sh install-hub.sh install --version vX.Y.Z --name 192.168.1.30
```

On Linux, DGX Spark, and TrueNAS, the installer binds only your private host IP by default (pass `--bind <private-ip>` when using a private DNS name for `--name`, and `--allow-public-bind` only if you intentionally expose a broader interface). On macOS Docker Desktop, port binding defaults to `0.0.0.0` so Sparks on your LAN can reach the Docker VM while `--name` sets the Hub’s TLS name or LAN IP.

### Windows (PowerShell)

Download `install-hub.ps1` and `SHA256SUMS` from the release, confirm the SHA-256 digest matches `SHA256SUMS` (`Get-FileHash install-hub.ps1 -Algorithm SHA256`), and run:

```powershell
.\install-hub.ps1 -Action install -Version vX.Y.Z -Name 192.168.1.30
```

On Windows Docker Desktop, `-Bind` defaults to `0.0.0.0` (overridable with `-Bind`) and `-Name` sets the LAN IP or DNS name in the Hub’s certificate.

Choose a 12 to 256 byte administrator password at the prompt. Keep it in a password manager. Setup initializes the Docker volume once, exports `cendele.crt` beside `compose.yaml` in `$HOME/cendele-hub`, prints its SHA-256 certificate fingerprint, and starts the Hub. Always open the exact name you chose.

To upgrade the Hub in place without losing your issuer certificate or paired Sparks, or to remove it cleanly:

```sh
sh install-hub.sh upgrade --version vX.Y.Z
sh install-hub.sh uninstall
sh install-hub.sh uninstall --purge
```

On Windows, run `.\install-hub.ps1 -Action upgrade -Version vX.Y.Z`, `.\install-hub.ps1 -Action uninstall` (keeps the data volume), or `.\install-hub.ps1 -Action uninstall -Purge` (removes the container, managed volume, and managed files).

## Open the dashboard

1. Transfer only the public file `cendele.crt` to each viewing device. Compare its SHA-256 fingerprint with the one printed during setup. Ignore letter case and separators.
2. Install the matching certificate as a trusted website issuer in the browser or device trust settings. On a shared computer, prefer a dedicated browser profile with its own certificate store. A trusted issuer can authenticate websites, so keep its private key on the Hub and protect the Docker volume.
3. Open `https://192.168.1.30:8443/` using your chosen address and enter the administrator password. If the browser warns about the connection, stop and check the name and fingerprint.
4. Sign out when finished. To stop the Hub and keep its identity, run `docker compose down` from your Hub installation directory (`$HOME/cendele-hub` or `%USERPROFILE%\cendele-hub`, or `deploy/hub` for a source build). Bring it back with `docker compose up -d`.

The Hub renews its website certificate automatically. If it reports a renewal failure, check that the volume is writable and contains the original issuer. Run `docker compose exec hub cendele hub renew` from that same Hub directory after correcting the problem. A replacement issuer requires a fresh trust check on every device.

## Add each Spark

The native agent targets DGX Spark (Ubuntu 24.04 Linux ARM64 with systemd and OpenSSL 3) and ships as a `.deb` package (`cendele-agent_<version>_arm64.deb`) and tarball on GitHub Releases, including the required `curl-COPYING`, `curl-version`, and `nvidia-COPYING` notices under `/usr/share/doc/cendele-agent/`.

### Recommended verified install

Download the installer and `SHA256SUMS` from a pinned release tag on each Spark, verify the installer before running it as root (using `sha256sum` or `gh attestation verify install-agent.sh --repo FeanorsCodeSL/Cendele`), and run it. The installer also verifies the `.deb` package against `SHA256SUMS` before calling `apt-get`/`dpkg`:

```sh
curl -fsSLO "https://github.com/FeanorsCodeSL/Cendele/releases/download/vX.Y.Z/install-agent.sh"
curl -fsSLO "https://github.com/FeanorsCodeSL/Cendele/releases/download/vX.Y.Z/SHA256SUMS"
sha256sum --ignore-missing -c SHA256SUMS
sudo sh install-agent.sh install --version vX.Y.Z
```

For convenience when you trust HTTPS directly to GitHub Releases (payload checksum verification still runs before installation):

```sh
curl -fsSL https://github.com/FeanorsCodeSL/Cendele/releases/latest/download/install-agent.sh | sudo sh
```

Pass `--method tarball` to install the standalone tarball fallback instead of the `.deb` package.

On DGX Spark with NVIDIA driver 580.196.07, the agent can read GPU counters directly from the driver. When the driver changes or shared readings are unavailable at startup, the agent tries NVIDIA’s management library. Memory and CPU use can then rise above the targets. [Check overhead](tests/hardware/protocol.md) again after upgrading drivers.

1. In the dashboard choose **Add Spark**, enter a unique name and choose **Create pairing code**. Compare the fingerprint with the one from the Hub console.
2. Run these commands on the Spark. Replace the example address and `HEX` with the Hub’s address and fingerprint. Enter the one-use code at the prompt.

```sh
sudo -u cendele cendele agent pair --hub https://192.168.1.30:8443 --fingerprint HEX
sudo systemctl enable --now cendele-agent
```

3. Open the Spark’s card and check its memory reading. Repeat with a different code for each Spark, including the machine running the Hub if you chose that location. Use the same trusted address on all three.

To upgrade an agent in place (preserving its pairing credentials and `/etc/cendele/agent.json`, and restarting automatically if already running) or remove it:

```sh
sudo sh install-agent.sh upgrade --version vX.Y.Z
sudo sh install-agent.sh uninstall
sudo sh install-agent.sh uninstall --purge
```

`uninstall` keeps pairing credentials and config (`dpkg -r cendele-agent`); `--purge` deletes them (`dpkg -P cendele-agent`). Because the agent statically links a minimal HTTP-only build of libcurl, upgrade to a new release for libcurl security updates.

Codes expire after ten minutes. Use **Cancel code** to withdraw an unused code. If pairing succeeded but the Spark lost its credential, stop the service with `sudo systemctl stop cendele-agent`. Choose **Replace credential** beside that name, repeat the pairing command and restart the service. The same card stays in place. Successful replacement disables the lost credential.

## Find a model

Each agent looks for vLLM on its own loopback port 8000. If a service uses a different local address, add it to `/etc/cendele/agent.json` on that Spark and restart the agent. For example, this also checks port 8100 locally.

```json
{"bindings":[{"ip":"127.0.0.1","port":8100}],"coordination_port":29501}
```

The agent can read permitted model names and counters. It never needs an inference password. If access is restricted, the dashboard keeps showing the Spark’s hardware.

## Follow a slowdown

Start with the model’s generation rate and request queue. If tokens slow down as the queue grows, tap that moment on the 15-minute chart or focus the chart and use the arrow keys to move one second at a time. Open a Spark by name to compare its GPU activity, available memory, memory stalls, power, temperatures and network traffic. The overview keeps your place when you return. Choose **Back to live** to see the newest readings.

![Spark detail view showing GPU activity, memory stalls, unified memory history, and Ethernet versus RDMA traffic at the selected second](docs/images/spark-detail.png)

- **First token** estimates how long 95% of requests waited for the first output token. It needs a full minute of uninterrupted readings with at least 20 first tokens. A slow start can happen even when generation speed looks normal.
- **KV cache** shows how full an inference engine’s cache is. Read it alongside available memory. The CPU and GPU share one memory pool on each Spark.
- **Review match** shows uncertain workers. Confirm a group only if the listed machines serve that model together. The dashboard leaves uncertain contributions out of totals. Giving a model two names never doubles its speed.

![Review match screen for confirming or dismissing uncertain multi-Spark workers](docs/images/review-match.png)

Each card shows the busiest network port. Expand **Memory history & network** to see every port. Ethernet and RDMA can share a physical link, so compare them separately.

A gap means the reading is missing. A measured zero stays visible. A sensor goes stale after three seconds without a valid reading. A Spark goes offline after ten seconds of silence. A disconnected browser shows when it last reached the Hub.

The Hub holds the latest 15 minutes in memory and clears the graphs on restart. Your sign-in settings, paired Sparks and saved decisions survive. A saved match needs fresh evidence before it applies.

## Compare the two locations

Use the [trial guide](tests/hardware/protocol.md) to compare the same inference workload with monitoring off and on. Run at least three pairs for each location and scenario. Download the prebuilt `cendele-measure_<version>_linux_<arch>.tar.gz` archive (`amd64` or `arm64`) from GitHub Releases, verify it against `SHA256SUMS`, extract it, and run:

```sh
./cendele measure compare --input trials.json --output report.json
```

The [input and report guide](docs/specification/measurement/comparison.md) explains the fields. Look for a repeated drop in tokens per second or a longer wait for the first token. Investigate either change even if memory, CPU and network use stay below target. An inconclusive result means the comparison needs more evidence. The tool reads your local file and never starts a workload or connects to a machine.

## Build from source

To build images and binaries locally from a checkout instead of using GitHub Releases:

```sh
cd deploy/hub
export CENDELE_BIND=192.168.1.30
docker compose build hub
docker compose run --rm hub hub init --name 192.168.1.30
docker compose run --rm -T --no-deps --entrypoint cat hub /data/issuer.crt > cendele.crt
openssl x509 -in cendele.crt -noout -fingerprint -sha256
docker compose up -d
```

To build the ARM64 Spark agent or the `measure` binary locally with Docker Buildx (enable Linux ARM64 emulation first on x86-64):

```sh
docker buildx build --platform linux/arm64 --target binary --build-arg ROLE=agent --output type=local,dest=.build/linux-arm64 -f deploy/hub/Dockerfile .
sudo sh deploy/agent/install.sh .build/linux-arm64/cendele

docker buildx build --target binary --build-arg ROLE=measure --output type=local,dest=.build/measure -f deploy/hub/Dockerfile .
```

To remove a local source-built agent install, run `sudo sh deploy/agent/uninstall.sh` (add `--purge` to delete state). Rebuild the agent with `--pull --no-cache` and reinstall for libcurl security updates.

## Map

- [How the Hub works](docs/specification/README.md)
- [Build and verification](docs/agents/verify.md)
- [The words Cendelë uses](GLOSSARY.md)
- [Design decisions](docs/adr/README.md)
- [Security policy](SECURITY.md)
- [License](LICENSE)
