import base64
import json
import re
import ssl
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from hub import Hub, docker, fingerprint, wait_until

IMAGE = "selenium/standalone-chromium@sha256:d0e779c70b1a656007100111274aebef9e40075a24bb6c138de2025de092e1b3"
ORIGIN = "https://localhost:8443"
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


class UntrustedCertificate(Exception):
    pass


class Browser:
    def __init__(self, container: str, issuer: str):
        self.container = container
        docker("exec", "-i", container, "certutil", "-A", "-d", "sql:/home/seluser/.pki/nssdb",
               "-t", "C,,", "-n", "Disposable Hub", stdin=issuer + "\n")
        capabilities = {
            "browserName": "chrome",
            "acceptInsecureCerts": False,
            "goog:chromeOptions": {
                "binary": "/usr/bin/chromium",
                "args": ["--headless", "--disable-background-networking", "--window-size=1376,900"],
            },
        }
        session = self._driver("/session", {"capabilities": {"alwaysMatch": capabilities}})
        if session["capabilities"]["acceptInsecureCerts"] is not False:
            raise AssertionError("Browser failed to enable certificate checks")
        self.version = session["capabilities"]["browserVersion"]
        self.session = session["sessionId"]

    def command(self, path: str, data: dict | None = None):
        return self._driver(f"/session/{self.session}{path}", data)

    def visit(self, path: str = "/") -> None:
        self.command("/url", {"url": ORIGIN + path})

    def script(self, script: str, *args: object):
        return self.command("/execute/sync", {"script": script, "args": args})

    def visible(self, text: str) -> bool:
        return self.script("return document.body.innerText.includes(arguments[0])", text)

    def element(self, selector: str) -> str:
        element = self.command("/element", {"using": "css selector", "value": selector})
        return f"/element/{element[ELEMENT]}"

    def click(self, selector: str) -> None:
        self.command(self.element(selector) + "/click", {})

    def sign_in(self, hub: Hub) -> None:
        self.visit()
        self.expect_login()
        self.command(self.element('input[type="password"]') + "/value", {"text": hub.password})
        self.click('form[action="/login"] button')
        wait_until(lambda: self.visible("Sign out"), "Waiting for the signed-in dashboard")

    def expect_login(self) -> None:
        if self.command("/url") != ORIGIN + "/login" or not self.visible("Sign in"):
            raise AssertionError("Expected the protected view to redirect to sign-in")

    def screenshot(self, path: Path) -> None:
        data = base64.b64decode(self.command("/screenshot"), validate=True)
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise AssertionError("Missing browser screenshot")
        path.write_bytes(data)

    def verified_chain(self, hub: Hub) -> dict[str, str]:
        output = docker("exec", "-i", self.container, "openssl", "s_client", "-showcerts",
                        "-connect", "127.0.0.1:8443", "-verify_hostname", "localhost",
                        "-verify_return_error", "-CAfile", "/dev/stdin", stdin=hub.issuer + "\n")
        chain = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", output, re.S)
        leaf, issuer = [fingerprint(ssl.PEM_cert_to_DER_cert(cert)) for cert in chain]
        if leaf != hub.leaf_digest() or issuer != hub.issuer_digest():
            raise AssertionError("Expected the serving certificate followed by the installed issuer")
        for cert, expected in zip(chain, ("TLS Web Server Authentication", "CA:TRUE, pathlen:0")):
            extensions = docker("exec", "-i", self.container, "openssl", "x509", "-noout",
                                "-ext", "basicConstraints,extendedKeyUsage", stdin=cert + "\n")
            if expected not in extensions:
                raise AssertionError(f"Missing X.509 extension {expected}")
        return {"issuer_sha256": issuer, "leaf_sha256": leaf}

    def leaf_digest(self) -> str:
        certs = self.command("/goog/cdp/execute", {
            "cmd": "Network.getCertificate",
            "params": {"origin": ORIGIN},
        })
        return fingerprint(base64.b64decode(certs["tableNames"][0], validate=True))

    def record(self, hub: Hub, directory: Path, **observations: object) -> None:
        evidence = {
            "platform": f"linux/{hub.arch}",
            "image": docker("image", "inspect", "-f", "{{.Id}}", hub.image),
            "chromium": self.version,
            "environment": "Local Docker, disposable trust and administrator, no physical deployment",
            **observations,
        }
        (directory / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(evidence))

    def _driver(self, path: str, data: dict | None):
        options = ["--data-binary", "@-"] if data is not None else []
        output = docker("exec", "-i", self.container, "curl", "-sS", "--max-time", "35",
                        *options, "http://127.0.0.1:9515" + path, stdin=json.dumps(data))
        value = json.loads(output)["value"]
        if isinstance(value, dict) and "error" in value:
            if value["error"] == "insecure certificate":
                raise UntrustedCertificate()
            raise RuntimeError(f"WebDriver {path} failed with {value['error']}")
        return value


@contextmanager
def chromium(issuer: str) -> Iterator[Browser]:
    container = docker("run", "-d", "--log-driver", "none", "-p", "127.0.0.1::8443",
                       "--shm-size=512m", "--entrypoint", "chromedriver", IMAGE, "--port=9515")
    try:
        yield Browser(container, issuer)
    finally:
        docker("rm", "-fv", container)


@contextmanager
def dashboard(hub: Hub) -> Iterator[Browser]:
    with chromium(hub.issuer) as browser:
        try:
            hub.start(network=browser.container)
            yield browser
        finally:
            hub.stop()
