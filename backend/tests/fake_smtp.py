"""A mail server on this computer that only keeps what it gets: python -m tests.fake_smtp

For development and for the tests. Start the API with
  MV_EMAIL_HOST=localhost MV_EMAIL_PORT=8025 MV_EMAIL_USE_TLS=false
  MV_DEFAULT_FROM_EMAIL=meadas@example.com MV_PUBLIC_URL=http://localhost:5173
It prints every e-mail, and writes the last one as a page if you give it the name of a file.
"""

import email
import email.policy
import sys
import threading
from email.message import EmailMessage
from pathlib import Path
from socketserver import StreamRequestHandler, ThreadingTCPServer


class Conversation(StreamRequestHandler):
    def say(self, text: str) -> None:
        self.wfile.write(f"{text}\r\n".encode())

    def handle(self) -> None:
        self.say("220 fake")
        while line := self.rfile.readline().decode().strip():
            word, server = line.split(" ")[0].upper(), self.server
            if word == "RCPT" and server.refuse:
                self.say(server.refuse)
            elif word == "DATA":
                self.say("354 go on")
                lines = []
                while (x := self.rfile.readline()) != b".\r\n":
                    lines.append(x.removeprefix(b"."))
                server.got(email.message_from_bytes(b"".join(lines), policy=email.policy.default))
                self.say("250 ok")
            elif word == "QUIT":
                return self.say("221 bye")
            else:
                self.say("250 ok")


class FakeSmtp(ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def __init__(self, port: int = 0):
        super().__init__(("127.0.0.1", port), Conversation)
        self.mails: list[EmailMessage] = []
        self.refuse = ""  # the answer to every address

    def got(self, m: EmailMessage) -> None:
        self.mails.append(m)

    @property
    def port(self) -> int:
        return self.server_address[1]

    def __enter__(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_args) -> None:
        self.shutdown()
        self.server_close()


class Printing(FakeSmtp):
    def got(self, m: EmailMessage) -> None:
        print(f"\nTo: {m['To']}\nSubject: {m['Subject']}\n")
        print(m.get_body(("plain",)).get_content(), flush=True)
        for path in sys.argv[1:2]:
            Path(path).write_text(m.get_body(("html",)).get_content(), encoding="utf-8")


if __name__ == "__main__":
    Printing(8025).serve_forever()
