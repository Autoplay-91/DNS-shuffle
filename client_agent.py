#!/usr/bin/env python3
"""DNS Shuffle Client Agent — zero pip dependencies, stdlib only."""
import http.server
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.error

SERVER_URL = os.environ.get("DNS_SHUFFLE_SERVER", "http://192.168.1.30:3300")
AGENT_PORT = int(os.environ.get("DNS_SHUFFLE_PORT", "3300"))
HEARTBEAT_INTERVAL = 30

hostname = socket.gethostname()


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def get_active_connection():
    try:
        output = subprocess.check_output(
            ["nmcli", "-t", "-f", "NAME,DEVICE", "con", "show", "--active"],
            text=True, timeout=5,
        )
        for line in output.strip().split("\n"):
            if line:
                return line.split(":")[0]
        return None
    except Exception:
        return None


def get_current_dns():
    connection = get_active_connection()
    if not connection:
        return {"connection": None, "dns_servers": []}
    try:
        output = subprocess.check_output(
            ["nmcli", "-t", "-f", "IP4.DNS", "con", "show", connection],
            text=True, timeout=5,
        )
        servers = []
        for line in output.strip().split("\n"):
            if line and line.startswith("IP4.DNS"):
                ip = line.split(":")[-1]
                if ip:
                    servers.append(ip)
        return {"connection": connection, "dns_servers": servers}
    except Exception:
        return {"connection": connection, "dns_servers": []}


def set_dns(primary, secondary=None):
    connection = get_active_connection()
    if not connection:
        return {"success": False, "error": "No active connection found"}
    dns_value = f"{primary} {secondary}" if secondary else primary
    try:
        subprocess.run(
            ["nmcli", "con", "mod", connection, "ipv4.dns", dns_value],
            check=True, capture_output=True, text=True, timeout=10,
        )
        subprocess.run(
            ["nmcli", "con", "up", connection],
            check=True, capture_output=True, text=True, timeout=15,
        )
        return {"success": True, "connection": connection, "dns": dns_value}
    except subprocess.CalledProcessError as e:
        return {"success": False, "error": e.stderr or str(e)}


def restart_network():
    try:
        subprocess.run(
            ["systemctl", "restart", "NetworkManager"],
            check=True, capture_output=True, text=True, timeout=15,
        )
        return {"success": True}
    except subprocess.CalledProcessError as e:
        return {"success": False, "error": e.stderr or str(e)}


def server_request(path, data=None):
    try:
        url = SERVER_URL + path
        body = json.dumps(data).encode() if data else None
        req = urllib.request.Request(url, data=body, method="POST" if body else "GET")
        if body:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        print(f"[agent] Server request failed: {e}", file=sys.stderr)
        return None


def register():
    ip = get_local_ip()
    result = server_request("/api/agent/register", {
        "hostname": hostname,
        "ip": ip,
        "port": AGENT_PORT,
    })
    if result:
        print(f"[agent] Registered with server as {hostname} ({ip})")


def deregister():
    ip = get_local_ip()
    server_request("/api/agent/deregister", {
        "hostname": hostname,
        "ip": ip,
        "port": AGENT_PORT,
    })
    print("[agent] Deregistered from server")


def heartbeat_loop():
    while True:
        time.sleep(HEARTBEAT_INTERVAL)
        ip = get_local_ip()
        server_request("/api/agent/heartbeat", {
            "hostname": hostname,
            "ip": ip,
            "port": AGENT_PORT,
        })


class AgentHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send_json({
                "status": "ok",
                "hostname": hostname,
                "ip": get_local_ip(),
                "port": AGENT_PORT,
            })
        elif self.path == "/status":
            dns = get_current_dns()
            self._send_json({
                "status": "ok",
                "hostname": hostname,
                "ip": get_local_ip(),
                "dns": dns,
            })
        else:
            self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else {}

        if self.path == "/switch":
            name = body.get("name", "")
            primary = body.get("primary", "")
            secondary = body.get("secondary", "")
            print(f"[agent] Switch request: {name} ({primary})")

            result = set_dns(primary, secondary)
            if result["success"]:
                restart_result = restart_network()
                print(f"[agent] Switched to {name}. Restart: {restart_result['success']}")
                self._send_json({
                    "success": True,
                    "name": name,
                    "ip": primary,
                    "network_restart": restart_result["success"],
                })
            else:
                print(f"[agent] Switch failed: {result.get('error')}")
                self._send_json({
                    "success": False,
                    "name": name,
                    "ip": primary,
                    "error": result.get("error", "Unknown error"),
                })
        elif self.path == "/shutdown":
            print("[agent] Shutdown requested")
            self._send_json({"status": "shutting down"})
            threading.Thread(target=lambda: (time.sleep(1), os.kill(os.getpid(), signal.SIGTERM))).start()
        else:
            self._send_json({"error": "Not found"}, 404)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()


def cleanup(signum, frame):
    deregister()
    sys.exit(0)


def main():
    ip = get_local_ip()
    print(f"[agent] DNS Shuffle Agent starting on {hostname} ({ip}:{AGENT_PORT})")
    print(f"[agent] Server: {SERVER_URL}")

    signal.signal(signal.SIGTERM, cleanup)
    signal.signal(signal.SIGINT, cleanup)

    register()

    heartbeat_thread = threading.Thread(target=heartbeat_loop, daemon=True)
    heartbeat_thread.start()

    server = http.server.HTTPServer(("0.0.0.0", AGENT_PORT), AgentHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        deregister()
        server.server_close()


if __name__ == "__main__":
    main()
