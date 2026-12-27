from dataclasses import dataclass
from email.message import Message
from html.parser import HTMLParser
from http.client import HTTPSConnection
from http.cookies import SimpleCookie
from urllib.parse import urlencode

from hub import Hub


@dataclass
class Reply:
    status: int
    headers: Message
    text: str

    def expect(self, status: int, location: str | None = None) -> "Reply":
        if self.status != status:
            raise AssertionError(f"Expected HTTP {status}, received HTTP {self.status}")
        if location is not None and self.headers.get("Location") != location:
            raise AssertionError(f"Expected redirect to {location}")
        return self

    def csrf(self) -> str:
        parser = Form()
        parser.feed(self.text)
        if not parser.token:
            raise AssertionError("Missing request-forgery token")
        return parser.token

    def cookies(self) -> SimpleCookie:
        cookies = SimpleCookie()
        for header in self.headers.get_all("Set-Cookie", []):
            cookies.load(header)
        return cookies


class Form(HTMLParser):
    token = ""

    def handle_starttag(self, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        fields = dict(attributes)
        if tag == "input" and fields.get("name") == "csrf":
            self.token = fields.get("value", "")


class Client:
    def __init__(self, hub: Hub):
        self.hub = hub
        self.cookies = SimpleCookie()

    def request(self, path: str, data: dict[str, str] | bytes | None = None, *,
                origin: str | None = None, host: str | None = None, token: str = "") -> Reply:
        authority = host or f"{self.hub.name}:{self.hub.port}"
        headers = {"Host": authority}
        if self.cookies:
            headers["Cookie"] = self.cookies.output(attrs=[], header="", sep="; ").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body = None
        if isinstance(data, bytes):
            headers["Content-Type"] = "application/json"
            body = data
        elif data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            origin = f"https://{authority}" if origin is None else origin
            body = urlencode(data).encode()
        if origin:
            headers["Origin"] = origin

        connection = HTTPSConnection(self.hub.name, self.hub.port, context=self.hub.trust)
        try:
            connection.sock = self.hub.connect()
            connection.request("POST" if data is not None else "GET", path, body=body, headers=headers)
            response = connection.getresponse()
            reply = Reply(response.status, response.headers, response.read().decode())
            for name, cookie in reply.cookies().items():
                if cookie.value:
                    self.cookies[name] = cookie.value
                else:
                    self.cookies.pop(name, None)
            return reply
        finally:
            connection.close()

    def sign_in(self) -> Reply:
        token = self.request("/login").expect(200).csrf()
        reply = self.request("/login", {"csrf": token, "password": self.hub.password})
        return reply.expect(303, "/")
