"""A small playit.gg for tests: claim, tunnels and the stdin/stdout program. Nothing here touches the real service."""
import json, sys, threading, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "ab" * 32


class Site:
    def __init__(self):
        self.claim, self.tunnels, self.calls, self.fail, self.slow = "WaitingForUserVisit", {}, [], {}, 1
        self.agent = str(uuid.uuid4())
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or "{}")
                code, out = me.answer(self.path, body, self.headers.get("Authorization"))
                raw = json.dumps(out).encode(); self.send_response(code); self.send_header("content-length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def answer(self, path, b, auth):
        self.calls.append((path, b))
        good = lambda d: (200, {"status": "success", "data": d})
        bad = lambda d: (400, {"status": "fail", "data": d})
        if path in self.fail: return self.fail[path]
        if path == "/claim/setup": return good(self.claim) if len(b["version"]) <= 64 else bad("VersionTextTooLong")
        if path == "/claim/exchange": return good({"secret_key": KEY}) if self.claim == "UserAccepted" else bad("NotAccepted")
        if auth != f"Agent-Key {KEY}": return 401, {"status": "error", "data": {"type": "auth", "message": "AuthRequired" if not auth else "InvalidAgentKey"}}
        if path == "/v1/agents/rundata":
            ready, pend = [], []
            for t in self.tunnels.values():
                if t["wait"] > 0: t["wait"] -= 1; pend.append({"id": t["id"], "name": t["name"], "status_msg": "Allocating"})
                else: ready.append({k: v for k, v in t.items() if k != "wait"})
            return good({"agent_id": self.agent, "tunnels": ready, "pending": pend, "notices": [], "permissions": {"is_self_managed": True, "has_premium": False, "account_status": "verified"}})
        if path == "/v1/tunnels/create":
            # the real site answers like this to a body it does not know (seen on 2026-12-19)
            if set(b) != {"name", "protocol", "origin", "endpoint", "enabled", "firewall_id"} or b["protocol"]["type"] not in ("tunnel-type", "raw-ports") or b["endpoint"]["type"] != "region":
                return 400, {"status": "error", "data": {"type": "validation", "message": "failed to parse body"}}
            raw = b["protocol"]["details"] if b["protocol"]["type"] == "raw-ports" else {}
            if raw.get("port_type") == "tcp": return bad("RequiresPlayitPremium")
            assert b["origin"]["data"]["agent_id"] == self.agent and b["name"].isascii() and (not raw or set(raw) == {"port_type", "port_count", "software_description"})
            i = str(uuid.uuid4()); n = len(self.tunnels) + 1; kind = None if raw else b["protocol"]["details"]
            self.tunnels[i] = {"id": i, "internal_id": n, "name": b["name"], "display_address": f"mundo-{n}.gl.joinmc.link", "port_type": "udp" if raw or kind == "minecraft-bedrock" else "tcp", "port_count": 1,
                               "tunnel_type": kind, "tunnel_type_display": kind or "custom", "agent_config": b["origin"]["data"]["config"], "disabled_reason": None, "wait": self.slow}
            return good({"id": i})
        if path == "/v1/tunnels/config": self.tunnels[b["tunnel_id"]]["agent_config"] = b["new_config"]; return good(None)
        if path == "/tunnels/delete": return good(None) if self.tunnels.pop(b["tunnel_id"], None) else bad("TunnelNotFound")
        return 404, {"status": "error", "data": {"type": "path-not-found"}}


PROGRAM = '''import json, sys
say = lambda k, d: print(json.dumps({"message_kind": k, "data": d}), flush=True)
say("hello", {"protocol": {"ipc_version": 3, "capabilities": []}})
for line in sys.stdin:
    r = json.loads(line); t = r["request"]["type"]
    if t == "subscribe":
        say("response", {"ipc_version": 3, "request_id": r["request_id"], "response": {"type": "subscribe", "data": {"protocol": {"ipc_version": 3}, "snapshot": {"status": {}, "lifecycle": {"state": "starting"}, "stats": {}}}}})
        say("event", {"ipc_version": 3, "event": {"type": "lifecycle", "data": {"state": "running", "data": {"tunnels": [], "notices": []}}}})
        say("event", {"ipc_version": 3, "event": {"type": "stats", "data": {"bytes_in": 2048, "bytes_out": 4096, "active_tcp": 2, "active_udp": 0}}})
'''
