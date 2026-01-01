import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DEFAULT_PARTS = Path(__file__).resolve().parent / "test_parts.json"


def main():
    parser = argparse.ArgumentParser(
        description="Serve the parts of a test suite in batches. The last part is held back until "
        "--release-delay seconds after the first request for a path; each path is its own suite."
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--parts", type=Path, default=DEFAULT_PARTS, help="JSON list of lists of test ids")
    parser.add_argument("--release-delay", type=float, default=2700, help="seconds, default 2700 (45 minutes)")
    args = parser.parse_args()
    parts = json.loads(args.parts.read_text())
    first_request = {}
    last = len(parts) - 1

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            try:
                cursor = int(parse_qs(url.query).get("cursor", ["0"])[0])
            except ValueError:
                self.reply(400, {"error": "invalid cursor"})
                return
            started = first_request.setdefault(url.path, time.monotonic())
            if cursor > last:
                self.reply(200, {"done": True})
            elif cursor == last and time.monotonic() < started + args.release_delay:
                self.reply(200, {"pending": True})
            else:
                self.reply(200, {"items": parts[cursor], "next": cursor + 1})

        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    print(
        f"serving {len(parts)} parts ({sum(len(part) for part in parts)} tests) on port {args.port}, "
        f"last part released {args.release_delay:g}s after the first request for a path",
        flush=True,
    )
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
