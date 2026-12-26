"""Micro simulado: devuelve en JSON lo que ha recibido.

El último segmento de la ruta permite forzar un fallo:
  .../slow          tarda más que el tiempo máximo del gateway
  .../garbage       contesta algo que no es HTTP
  .../status/<n>    contesta con ese código y un error propio del micro
"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SERVICE = os.environ["SERVICE"]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle_any(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        segments = self.path.split("?")[0].split("/")

        if segments[-1] == "garbage":
            self.wfile.write(b"esto no es HTTP\r\n\r\n")
            self.close_connection = True
            return
        if segments[-1] == "slow":
            time.sleep(20)

        status, payload = 200, {
            "service": SERVICE,
            "method": self.command,
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body.decode(),
        }
        if segments[-2] == "status":
            status = int(segments[-1])
            payload = {"code": "SERVICE_OWN_ERROR", "message": SERVICE, "details": {"a": 1}}

        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = handle_any


ThreadingHTTPServer(("", 8000), Handler).serve_forever()
