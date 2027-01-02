"""A minimal development mailbox that speaks SMTP on localhost and keeps what it receives."""

import socketserver
import threading


class Mailbox(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, reject: str = ""):
        super().__init__(("127.0.0.1", 0), Handler)
        self.messages: list[bytes] = []
        self.reject = reject  # "recipient" refuses the address; "drop" hangs up after the message

    @property
    def port(self) -> int:
        return self.server_address[1]

    def __enter__(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.shutdown()
        self.server_close()


class Handler(socketserver.StreamRequestHandler):
    def say(self, line: str):
        self.wfile.write(f"{line}\r\n".encode())

    def handle(self):
        self.say("220 localhost test mailbox")
        while line := self.rfile.readline():
            command = line.decode(errors="replace").strip().upper()
            if command.startswith("RCPT") and self.server.reject == "recipient":
                self.say("550 no such user")
            elif command == "DATA":
                self.say("354 go ahead")
                body = []
                while (chunk := self.rfile.readline()) and chunk != b".\r\n":
                    body.append(chunk[1:] if chunk.startswith(b"..") else chunk)
                self.server.messages.append(b"".join(body))
                if self.server.reject == "drop":
                    return
                self.say("250 accepted")
            elif command == "QUIT":
                self.say("221 bye")
                return
            else:
                self.say("250 ok")
