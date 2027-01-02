"""A stand-in for Docker, and what starts a stand-in on a port of its own."""

import socket
import threading
import time
import urllib.request


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url: str, headers: dict | None = None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + 60
    while True:
        try:
            return opener.open(
                urllib.request.Request(url, headers=headers or {}), timeout=2
            ).close()
        except urllib.error.HTTPError:
            return None  # it answers
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.05)


class FakeDocker:
    """Docker, as far as the board uses it: a store of labelled objects, and no shared prune."""

    def __init__(self):
        import uvicorn
        from starlette.applications import Starlette
        from starlette.responses import JSONResponse
        from starlette.routing import Route

        self.reset()

        async def run(request):
            asked = await request.json()
            output, code = self.run(asked["arguments"])
            return JSONResponse({"output": output, "code": code})

        port = free_port()
        self.url = f"http://127.0.0.1:{port}/docker"
        app = Starlette(routes=[Route("/docker", run, methods=["POST"])])
        self.server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
        )
        threading.Thread(target=self.server.run, daemon=True).start()
        wait_for(self.url)

    def reset(self):
        self.objects = {}
        self.seen = []
        self.fail = False
        self.in_use_images = set()
        self.add("image", "pre-existing", {})

    def add(self, kind, id, labels):
        self.objects.setdefault(kind, {})[id] = dict(labels)

    def run(self, args) -> tuple[str, int]:
        self.seen.append(args)
        labels = []
        i = 0
        while i < len(args):
            if args[i] == "--filter":
                labels.append(args[i + 1])
                i += 2
            elif args[i].startswith("--filter="):
                labels.append(args[i].split("=", 1)[1])
                i += 1
            else:
                i += 1
        filters = [f.split("=", 1) for f in labels if f.startswith("label=")]
        filters = [f[1].split("=", 1) for f in filters]

        def matching(kind):
            return [
                id
                for id, has in self.objects.get(kind, {}).items()
                if all(has.get(key) == value for key, value in filters)
            ]

        if self.fail:
            return "Cannot connect to the Docker daemon", 1
        if args[0] == "ps" and "-aq" in args:
            return "\n".join(matching("container")), 0
        if args[0] == "images" and "-q" in args:
            return "\n".join(matching("image")), 0
        if args[:2] == ["volume", "ls"] and "-q" in args:
            return "\n".join(matching("volume")), 0
        if args[:2] == ["network", "ls"] and "-q" in args:
            return "\n".join(matching("network")), 0
        if args[:2] == ["buildx", "inspect"]:
            return args[2], 0 if args[2] in self.objects.get("builder", {}) else 1
        if args[:2] == ["buildx", "rm"]:
            del self.objects["builder"][args[2]]
            return args[2], 0
        if args[:2] == ["image", "rm"]:
            ids = [a for a in args[2:] if not a.startswith("-")]
            used = [id for id in ids if id in self.in_use_images]
            if used:
                return f"conflict: image is being used by {', '.join(used)}", 1
            for id in ids:
                self.objects.get("image", {}).pop(id, None)
            return "\n".join(ids), 0
        if args[0] == "rm":
            ids = [a for a in args[1:] if not a.startswith("-")]
            for id in ids:
                self.objects.get("container", {}).pop(id, None)
            return "\n".join(ids), 0
        if args[:2] in (["volume", "rm"], ["network", "rm"]):
            kind = args[0]
            ids = [a for a in args[2:] if not a.startswith("-")]
            for id in ids:
                self.objects.get(kind, {}).pop(id, None)
            return "\n".join(ids), 0
        return f"docker: unsupported command {' '.join(args)}", 1
