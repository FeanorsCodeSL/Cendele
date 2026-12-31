# Cendelë

<a href="https://feanorscode.com/en#cendele"><img src="docs/images/card.png" alt="Cendelë. A Spark dashboard under 10 MiB." width="100%"></a>

**A DGX Spark dashboard under 10 MiB per Spark.**

[![CI](https://github.com/FeanorsCodeSL/Cendele/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/FeanorsCodeSL/Cendele/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/FeanorsCodeSL/Cendele?label=release)](https://github.com/FeanorsCodeSL/Cendele/releases/latest)
[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Watch your DGX Spark cluster from one private dashboard without stealing unified memory or CPU from your models. Built in [Blood](https://github.com/anomalyco/blood), Cendelë compiles down to compact ~1 MiB native binaries — one Dockerized Hub and one read-only agent per Spark — instead of a heavy stack of exporters, time-series databases and managed runtimes. It finds the models running on each Spark by itself, whichever of the [supported engines](#supported-engines) serves them. Spot the exact second a model slows down and compare GPU activity, memory stalls, KV cache and RDMA traffic across every Spark, however many browser tabs you open.

## Why Cendelë

On a DGX Spark, the CPU and GPU share one unified memory pool, so every megabyte spent on monitoring competes directly with model weights and KV cache. General-purpose dashboards usually pair separate GPU and host exporters with a time-series database, a query server, a reverse proxy and a heavy web bundle. Cendelë replaces that whole stack with small native executables built in [Blood](https://github.com/anomalyco/blood):

- **Minimal memory and CPU footprint.** Compiling with Blood avoids managed runtimes and garbage-collected servers, keeping the Hub and agent executables around 1 MiB each. Each Spark agent stays under 10 MiB of resident memory, measured on the DGX Spark, with strict targets for the rest: under 0.5% of one CPU core and under 5 KiB/s on the wire. An empty Hub targets under 30 MiB. On three idle Sparks with driver 580.196.11 and no engine running, one minute of measurement gave 8.0 to 8.1 MiB of memory, about 0.3% of one core and 2.4 KiB/s for each agent.
- **Direct GPU telemetry without NVML or CUDA.** On [supported DGX Spark drivers](#supported-drivers), the agent reads GPU counters straight from NVIDIA’s read-only shared telemetry page instead of loading NVML or CUDA, which alone uses more memory than the entire agent budget.
- **One container, no database or reverse proxy.** The Hub runs in a single Docker container serving HTTPS directly with server-rendered HTML, inline SVG charts and lightweight browser scripts (under 100 KiB of scripts and styles). It holds the rolling 15-minute timeline in memory rather than writing continuous telemetry to disk, and each Spark sends one reading per second regardless of how many browser tabs are open.
- **Locked down by default.** The agent opens no listening ports and runs under a dedicated unprivileged systemd service with strict filesystem and syscall restrictions. The Hub runs as a read-only container with all Linux capabilities dropped.
- **Built-in overhead verification.** Rather than taking low overhead on faith, Cendelë includes an offline comparison tool (`cendele measure compare`) to verify whether monitoring measurably changes generation speed or first-token latency on your own hardware.

## Supported drivers

These DGX Spark drivers from NVIDIA’s 580 branch are read directly, without loading NVML. If the driver refuses that access, the agent falls back to NVML, and the card says so.

`580.95.05`, `580.126.09`, `580.142`, `580.159.03`, `580.173.02`, `580.178.04`, `580.196.07` and `580.196.11`

Each Spark’s card shows its driver version and how it is being read.

- **Another 580 driver:** the agent tests direct reading for up to ten seconds and uses it only if every value makes sense. The card marks the driver as not yet verified.
- **Driver 590 or later, or a machine that isn’t a DGX Spark:** unsupported. The agent falls back to NVIDIA’s management library (NVML), so readings may still appear, but the agent then uses more than its 10 MiB budget.

## Supported engines

A Spark can run any mix of these engines and models at the same time. Every engine is shown with the same figures, so you can compare them.

| Engine | Speed | Requests in progress | Queue | First token | KV cache |
|---|---|---|---|---|---|
| vLLM | Live | Yes | Yes | Yes | Yes |
| SGLang 1.0.1 or later, started with `--enable-metrics` | Live | Yes | Yes | Yes | Yes |
| TensorFold | Live | Yes | Yes | Yes | Yes |
| llama.cpp | Live | Yes | No | No | No |
| Ollama on the host | Live | Yes | No | No | No |
| Ollama 0.41 or later in a container | One-minute average | Yes | Yes | Yes | No |
| TensorRT-LLM with its metrics turned on | One-minute average | Yes | Yes | Yes | Yes |
| NVIDIA NIM running vLLM or SGLang | Live | Yes | Yes | Yes | Yes |

Some engines count tokens only when a request finishes. Their speed is shown as a one-minute average and stays out of the live total. The dashboard shows **Not reported** for a figure an engine never gives, and **Unavailable** for one that should be there but is missing.

## Start the Hub

Run the Hub in Docker on a DGX Spark, Linux host, TrueNAS, macOS, or Windows machine with Docker Compose and a private IP address or DNS name that stays the same. The prebuilt multi-architecture image (`ghcr.io/feanorscodesl/cendele-hub`) runs on both `amd64` and `arm64` without cloning the repository or compiling locally.

For public releases, you can also check which repository built a downloaded installer. Run `gh attestation verify install-hub.sh --repo FeanorsCodeSL/Cendele` before installation, using `install-hub.ps1` or `install-agent.sh` for the other installers.

### Linux, DGX Spark, TrueNAS, and macOS

Replace `vX.Y.Z` with the release tag and `192.168.1.30` with your Hub’s address. On macOS, use `shasum -a 256` in place of `sha256sum`. The installer runs only if both downloads succeed and its checksum matches the release.

```sh
curl -fsSLO "https://github.com/FeanorsCodeSL/Cendele/releases/download/vX.Y.Z/install-hub.sh" &&
curl -fsSLO "https://github.com/FeanorsCodeSL/Cendele/releases/download/vX.Y.Z/SHA256SUMS" &&
checksum=$(grep -E '^[0-9a-f]{64}  install-hub\.sh$' SHA256SUMS) &&
printf '%s\n' "$checksum" | sha256sum -c - &&
sh install-hub.sh install --version vX.Y.Z --name 192.168.1.30
```

On Linux, DGX Spark, and TrueNAS, the installer binds only your private host IP by default (pass `--bind <private-ip>` when using a private DNS name for `--name`, and `--allow-public-bind` only if you intentionally expose a broader interface). On macOS Docker Desktop, port binding defaults to `0.0.0.0` so Sparks on your LAN can reach the Docker VM while `--name` sets the Hub’s TLS name or LAN IP.

### Windows (PowerShell)

Download `install-hub.ps1` and `SHA256SUMS` from the same release. In that folder, replace `vX.Y.Z` with the release tag and `192.168.1.30` with your Hub’s address. PowerShell checks the installer before running it.

```powershell
& {
    $hash = (Get-FileHash .\install-hub.ps1 -Algorithm SHA256 -ErrorAction Stop).Hash
    if ((Get-Content .\SHA256SUMS -ErrorAction Stop) -notcontains "$hash  install-hub.ps1") {
        throw "The Hub installer checksum does not match this release."
    }
    .\install-hub.ps1 -Action install -Version vX.Y.Z -Name 192.168.1.30
}
```

On Windows Docker Desktop, `-Bind` defaults to `0.0.0.0` (overridable with `-Bind`) and `-Name` sets the LAN IP or DNS name in the Hub’s certificate.

Choose a 12 to 256 byte administrator password at the prompt. Keep it in a password manager. Setup initializes the Docker volume once, exports `cendele.crt` beside `compose.yaml` in `$HOME/cendele-hub`, prints its SHA-256 certificate fingerprint, and starts the Hub. Always open the exact name you chose.

### Upgrade or remove the Hub

Upgrade the Hub before the agents. A newer Hub understands older agents, while an older Hub ignores what newer agents add. Restarting the Hub clears the last 15 minutes of graphs.

Choose **one** action. Use the verified installer for your platform.

| Action | Linux and macOS | Windows PowerShell |
|---|---|---|
| Upgrade and keep the issuer certificate and paired Sparks | `sh install-hub.sh upgrade --version vX.Y.Z` | `.\install-hub.ps1 -Action upgrade -Version vX.Y.Z` |
| Remove the container and keep all Hub data | `sh install-hub.sh uninstall` | `.\install-hub.ps1 -Action uninstall` |
| **Permanently delete Hub data**, including the issuer, administrator settings, paired Sparks and saved matches | `sh install-hub.sh uninstall --purge` | `.\install-hub.ps1 -Action uninstall -Purge` |

## Open the dashboard

![Cluster overview showing three models on three DGX Sparks and a selected slowdown on the 15-minute timeline](docs/images/overview.png)

1. Transfer only the public file `cendele.crt` to each viewing device. Compare its SHA-256 fingerprint with the one printed during setup. Ignore letter case and separators.
2. Install the matching certificate as a trusted website issuer in the browser or device trust settings. On a shared computer, prefer a dedicated browser profile with its own certificate store. A trusted issuer can authenticate websites, so keep its private key on the Hub and protect the Docker volume.
3. Open `https://192.168.1.30:8443/` using your chosen address and enter the administrator password. If the browser warns about the connection, stop and check the name and fingerprint.
4. Sign out when finished. To stop the Hub and keep its identity, run `docker compose down` from your Hub installation directory (`$HOME/cendele-hub` or `%USERPROFILE%\cendele-hub`, or `deploy/hub` for a source build). Bring it back with `docker compose up -d`.

The Hub renews its website certificate automatically. If it reports a renewal failure, check that the volume is writable and contains the original issuer. Run `docker compose exec hub cendele hub renew` from that same Hub directory after correcting the problem. A replacement issuer requires a fresh trust check on every device.

## Add each Spark

The native agent targets DGX Spark (Ubuntu 24.04 Linux ARM64 with systemd and OpenSSL 3) and ships as a `.deb` package (`cendele-agent_<version>_arm64.deb`) and tarball on GitHub Releases, including the required `curl-COPYING`, `curl-version`, and `nvidia-COPYING` notices under `/usr/share/doc/cendele-agent/`.

### Recommended verified install

On each Spark, replace `vX.Y.Z` with the release tag. The commands check the installer before running it as root. The installer then checks the package before installing it.

```sh
curl -fsSLO "https://github.com/FeanorsCodeSL/Cendele/releases/download/vX.Y.Z/install-agent.sh" &&
curl -fsSLO "https://github.com/FeanorsCodeSL/Cendele/releases/download/vX.Y.Z/SHA256SUMS" &&
checksum=$(grep -E '^[0-9a-f]{64}  install-agent\.sh$' SHA256SUMS) &&
printf '%s\n' "$checksum" | sha256sum -c - &&
sudo sh install-agent.sh install --version vX.Y.Z
```

For the standalone tarball, append `--method tarball` to the last line.

1. In the dashboard choose **Add Spark**, enter a unique name and choose **Create pairing code**. Compare the fingerprint with the one from the Hub console.
2. Run these commands on the Spark. Replace the example address and `HEX` with the Hub’s address and fingerprint. Enter the one-use code at the prompt.

```sh
sudo -u cendele cendele agent pair --hub https://192.168.1.30:8443 --fingerprint HEX
sudo systemctl enable --now cendele-agent
```

3. Open the Spark’s card and check its memory reading. Repeat with a different code for each Spark, including the machine running the Hub if you chose that location. Use the same trusted address on all three.

Codes expire after ten minutes. Use **Cancel code** to withdraw an unused code. If pairing succeeded but the Spark lost its credential, stop the service with `sudo systemctl stop cendele-agent`. Choose **Replace credential** beside that name, repeat the pairing command and restart the service. The same card stays in place. Successful replacement disables the lost credential.

### Upgrade or remove the agent

Choose **one** action using the verified installer. Upgrade to a new release for security updates to the agent’s bundled libcurl.

| Action | Command |
|---|---|
| Upgrade, keep pairing and configuration, and restart the agent if running | `sudo sh install-agent.sh upgrade --version vX.Y.Z` |
| Remove the agent and keep its pairing and configuration | `sudo sh install-agent.sh uninstall` |
| **Permanently delete managed pairing credentials and configuration** when removing the agent | `sudo sh install-agent.sh uninstall --purge` |

Purge removes the `cendele` account only if Cendelë created it and it still serves only the agent. Groups used by other accounts stay in place. If a process is still using the account, purge reports an error. Stop that process and repeat the same purge command. Credentials and configuration may already be gone.

## Find a model

Start your engines as usual. Each agent finds the [supported engines](#supported-engines) running on its own Spark, on any port their start command names and in or out of a container, and their models appear on the overview within a few seconds. Each row names the model, its engine and the Sparks it runs on. An agent follows up to eight model services at a time.

The agent recognizes an engine by its start command and sends only requests that are safe for that engine. It never wakes a sleeping model. An unrelated program that already holds an engine’s port receives at most a harmless question about which models it serves.

If an engine isn’t found, for example because it starts through a custom script or is an Ollama on a port other than 11434, add its address to `/etc/cendele/agent.json` on that Spark and restart the agent. `kind` is optional and tells the agent which engine to expect: `vllm`, `sglang`, `tensorfold`, `llamacpp`, `ollama`, `trtllm`, `nim-vllm` or `nim-sglang`.

```json
{"bindings":[{"ip":"127.0.0.1","port":8100,"kind":"vllm"}],"coordination_port":29501}
```

The agent can read permitted model names and counters. It never needs an inference password. If an engine gives no readings, open its Spark to see why and what to change. The Spark’s hardware stays visible either way.

## Follow a slowdown

The top of the overview adds up live speed, requests in progress and queue across every model. Below it, each model has its own line on the chart and its own row.

Start with the model’s speed and request queue. If tokens slow down as the queue grows, tap that moment on the 15-minute chart or focus the chart and use the arrow keys to move one second at a time. Open a Spark by name to compare its GPU activity, available memory, memory stalls, power, temperatures and network traffic. The overview keeps your place when you return. Choose **Back to live** to see the newest readings.

![Spark detail view showing GPU activity, memory stalls, unified memory history, the driver, Ethernet versus RDMA traffic and the served model at the selected second](docs/images/spark-detail.png)

- **First token** estimates how long 95% of requests waited for the first output token. It needs a full minute of uninterrupted readings with at least 20 first tokens. A slow start can happen even when generation speed looks normal.
- **KV cache** shows how full an inference engine’s cache is. Read it alongside available memory. The CPU and GPU share one memory pool on each Spark.
- **Cendelë memory** on each Spark’s card shows how much memory the agent itself is using.
- **Review match** shows uncertain workers. Confirm a group only if the listed machines serve that model together. The dashboard leaves uncertain contributions out of totals. Different models can run on the same Sparks at the same time without affecting each other’s groups. Giving a model two names never doubles its speed.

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
- [Contributing and reporting issues](CONTRIBUTING.md)
- [License](LICENSE)
