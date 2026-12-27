# Cendelë

A private dashboard for your DGX Sparks. You can run the Hub in Docker on TrueNAS or on a Spark. Your browser connects to one address on your own network.

## Start the Hub

Use a machine with Docker Compose and a private IP address that stays the same. From this checkout on the Docker host, replace `192.168.1.30` in both places with that address. The first build downloads the compiler and libraries. It can take several minutes.

```sh
cd deploy/hub
export CENDELE_BIND=192.168.1.30
docker compose build hub
docker compose run --rm hub hub init --name 192.168.1.30
docker compose run --rm -T --no-deps --entrypoint cat hub /data/issuer.crt > cendele.crt
openssl x509 -in cendele.crt -noout -fingerprint -sha256
docker compose up -d
```

Choose a 12 to 256 byte administrator password at the prompt. Keep it in a password manager. Setup runs once per volume. To use a private DNS name, give that name to `--name` and keep the IP address in `CENDELE_BIND`. Always open the exact name you chose.

## Open the dashboard

1. Transfer only the public file `cendele.crt` to each viewing device. Compare its SHA-256 fingerprint with the one printed during setup. Ignore letter case and separators.
2. Install the matching certificate as a trusted website issuer in the browser or device trust settings. On a shared computer, prefer a dedicated browser profile with its own certificate store. A trusted issuer can authenticate websites, so keep its private key on the Hub and protect the Docker volume.
3. Open `https://192.168.1.30:8443/` using your chosen address and enter the administrator password. If the browser warns about the connection, stop and check the name and fingerprint.
4. Sign out when finished. To stop the Hub and keep its identity, use `docker compose down` from the same directory. Bring it back with `docker compose up -d`.

The Hub renews its website certificate automatically. If it reports a renewal failure, check that the volume is writable and contains the original issuer. Run `docker compose exec hub cendele hub renew` after correcting the problem. A replacement issuer requires a fresh trust check on every device.

## Map

- [How the Hub works](docs/specification/README.md)
- [Build and verification](docs/agents/verify.md)
- [The words Cendelë uses](GLOSSARY.md)
- [Design decisions](docs/adr/README.md)
