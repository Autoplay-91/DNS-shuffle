import json
import logging
import os
import time
from collections import deque
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler
from flask import Flask, render_template, jsonify, request, Response
from flask_socketio import SocketIO, emit
from apscheduler.schedulers.background import BackgroundScheduler
from config import CHECK_INTERVAL, AUTO_SWITCH, WEB_PORT
from dns_manager import test_all_dns

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "logs")
DATA_DIR = os.path.join(BASE_DIR, "data")
HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
CLIENTS_FILE = os.path.join(DATA_DIR, "clients.json")
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

logger = logging.getLogger("dns-shuffle")
logger.setLevel(logging.INFO)

console_handler = logging.StreamHandler()
console_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(console_handler)

file_handler = TimedRotatingFileHandler(
    os.path.join(LOG_DIR, "dns-shuffle.log"),
    when="h",
    interval=1,
    backupCount=24,
)
file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(file_handler)

app = Flask(__name__)
app.config["SECRET_KEY"] = "dns-shuffle-secret"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

MAX_HISTORY = 2880
HISTORY_SECONDS = 86400
AGENT_HEARTBEAT_TIMEOUT = 90

known_clients = {}


def load_history():
    try:
        with open(HISTORY_FILE, "r") as f:
            data = json.load(f)
            cutoff = datetime.now().timestamp() - HISTORY_SECONDS
            filtered = [h for h in data if datetime.fromisoformat(h["time"]).timestamp() >= cutoff]
            return deque(filtered)
    except (FileNotFoundError, json.JSONDecodeError):
        return deque()


def save_history():
    try:
        with open(HISTORY_FILE, "w") as f:
            json.dump(list(state["history"]), f)
    except Exception as e:
        logger.error(f"Failed to save history: {e}")


def load_clients():
    try:
        with open(CLIENTS_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_clients():
    try:
        with open(CLIENTS_FILE, "w") as f:
            json.dump(known_clients, f, indent=2)
    except Exception as e:
        logger.error(f"Failed to save clients: {e}")


known_clients = load_clients()

state = {
    "auto_switch": AUTO_SWITCH,
    "dns_results": [],
    "last_check": None,
    "switch_count": 0,
    "activity_log": [],
    "history": load_history(),
}


def get_client_status(key):
    client = known_clients.get(key, {})
    last_seen = client.get("last_seen", 0)
    online = (time.time() - last_seen) < AGENT_HEARTBEAT_TIMEOUT if last_seen else False
    return {
        "hostname": client.get("hostname", "unknown"),
        "ip": client.get("ip", ""),
        "port": client.get("port", 3300),
        "online": online,
        "last_seen": last_seen,
        "on_boot": client.get("on_boot", False),
    }


def get_all_clients():
    return [
        {"key": k, **get_client_status(k)}
        for k in known_clients
    ]


def run_dns_check():
    logger.info("Running DNS check...")
    results = test_all_dns()
    now = datetime.now()
    state["dns_results"] = results
    state["last_check"] = now.isoformat()

    snapshot = {
        "time": now.isoformat(),
        "results": {r["name"]: r["response_time"] for r in results},
    }
    state["history"].append(snapshot)
    cutoff = now.timestamp() - HISTORY_SECONDS
    while state["history"] and datetime.fromisoformat(state["history"][0]["time"]).timestamp() < cutoff:
        state["history"].popleft()

    save_history()

    best = results[0] if results else None
    if best and best["status"] == "ok":
        check_entry = {
            "time": now.isoformat(),
            "dns": best["name"],
            "ip": best["primary"],
            "reason": f"check — {best['response_time']:.1f}ms",
        }
        state["activity_log"].insert(0, check_entry)
        if len(state["activity_log"]) > 100:
            state["activity_log"] = state["activity_log"][:100]

    socketio.emit("dns_update", {
        "results": results,
        "last_check": state["last_check"],
        "auto_switch": state["auto_switch"],
        "switch_count": state["switch_count"],
        "history": list(state["history"]),
        "clients": get_all_clients(),
    })


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/dns-results")
def api_dns_results():
    return jsonify({
        "results": state["dns_results"],
        "last_check": state["last_check"],
        "auto_switch": state["auto_switch"],
        "switch_count": state["switch_count"],
        "history": list(state["history"]),
        "clients": get_all_clients(),
    })


@app.route("/api/switch-dns", methods=["POST"])
def api_switch_dns():
    data = request.get_json()
    name = data.get("name")
    primary = data.get("primary")
    secondary = data.get("secondary")
    target_ip = data.get("target_ip")
    target_port = data.get("target_port", 3300)

    if not name or not primary:
        return jsonify({"error": "name and primary IP required"}), 400

    if target_ip:
        import urllib.request
        try:
            url = f"http://{target_ip}:{target_port}/switch"
            body = json.dumps({"name": name, "primary": primary, "secondary": secondary}).encode()
            req = urllib.request.Request(url, data=body, method="POST")
            req.add_header("Content-Type", "application/json")
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode())

            entry = {
                "time": datetime.now().isoformat(),
                "dns": name,
                "ip": primary,
                "reason": f"sent to {target_ip}",
            }
            if not result.get("success"):
                entry["error"] = result.get("error", "Switch failed")
            state["activity_log"].insert(0, entry)
            if len(state["activity_log"]) > 100:
                state["activity_log"] = state["activity_log"][:100]

            return jsonify({"success": result.get("success", False), "dns": name, "target": target_ip, "detail": result})
        except Exception as e:
            return jsonify({"error": f"Cannot reach agent at {target_ip}:{target_port}: {e}"}), 502

    return jsonify({"error": "No target client specified"}), 400


@app.route("/api/toggle-auto", methods=["POST"])
def api_toggle_auto():
    data = request.get_json()
    state["auto_switch"] = data.get("auto", not state["auto_switch"])
    socketio.emit("config_update", {"auto_switch": state["auto_switch"]})
    return jsonify({"auto_switch": state["auto_switch"]})


@app.route("/api/test-domain", methods=["POST"])
def api_test_domain():
    data = request.get_json()
    domain = data.get("domain", "").strip()
    if not domain:
        return jsonify({"error": "Domain is required"}), 400
    domain = domain.replace("http://", "").replace("https://", "").split("/")[0]
    results = test_all_dns(domain=domain)
    return jsonify({"domain": domain, "results": results})


@app.route("/api/history-24h")
def api_history_24h():
    return jsonify({"history": list(state["history"])})


@app.route("/api/agent/register", methods=["POST"])
def api_agent_register():
    data = request.get_json()
    hostname = data.get("hostname", "unknown")
    ip = data.get("ip", request.remote_addr)
    port = data.get("port", 3300)
    key = f"{ip}:{port}"
    known_clients[key] = {
        "hostname": hostname,
        "ip": ip,
        "port": port,
        "last_seen": time.time(),
        "on_boot": known_clients.get(key, {}).get("on_boot", False),
    }
    save_clients()
    logger.info(f"Agent registered: {hostname} ({ip}:{port})")
    socketio.emit("clients_update", {"clients": get_all_clients()})
    return jsonify({"status": "ok"})


@app.route("/api/agent/deregister", methods=["POST"])
def api_agent_deregister():
    data = request.get_json()
    ip = data.get("ip", request.remote_addr)
    port = data.get("port", 3300)
    key = f"{ip}:{port}"
    if key in known_clients:
        known_clients[key]["last_seen"] = 0
        save_clients()
        logger.info(f"Agent deregistered: {ip}:{port}")
        socketio.emit("clients_update", {"clients": get_all_clients()})
    return jsonify({"status": "ok"})


@app.route("/api/agent/heartbeat", methods=["POST"])
def api_agent_heartbeat():
    data = request.get_json()
    ip = data.get("ip", request.remote_addr)
    port = data.get("port", 3300)
    key = f"{ip}:{port}"
    if key in known_clients:
        known_clients[key]["last_seen"] = time.time()
    return jsonify({"status": "ok"})


@app.route("/api/agent/add", methods=["POST"])
def api_agent_add():
    data = request.get_json()
    ip = data.get("ip", "").strip()
    hostname = data.get("hostname", ip)
    port = data.get("port", 3300)
    if not ip:
        return jsonify({"error": "IP required"}), 400
    key = f"{ip}:{port}"
    known_clients[key] = {
        "hostname": hostname,
        "ip": ip,
        "port": port,
        "last_seen": 0,
        "on_boot": False,
    }
    save_clients()
    socketio.emit("clients_update", {"clients": get_all_clients()})
    return jsonify({"status": "ok", "key": key})


@app.route("/api/agent/remove", methods=["POST"])
def api_agent_remove():
    data = request.get_json()
    key = data.get("key", "")
    if key in known_clients:
        del known_clients[key]
        save_clients()
        socketio.emit("clients_update", {"clients": get_all_clients()})
    return jsonify({"status": "ok"})


@app.route("/api/agent/install-script")
def api_agent_install_script():
    server_ip = request.host.split(":")[0]
    script = f'''#!/bin/bash
set -e
SERVER="{server_ip}"
PORT=3300
INSTALL_DIR="$HOME/.dns-shuffle-agent"

echo "DNS Shuffle Agent Installer"
echo "Server: $SERVER"

mkdir -p "$INSTALL_DIR"
curl -s "http://$SERVER:$PORT/api/agent/download" -o "$INSTALL_DIR/agent.py"
chmod +x "$INSTALL_DIR/agent.py"

mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/dns-shuffle-agent.service << EOF
[Unit]
Description=DNS Shuffle Client Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Environment=DNS_SHUFFLE_SERVER=http://$SERVER:$PORT
ExecStart=/usr/bin/python3 $INSTALL_DIR/agent.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable dns-shuffle-agent.service
systemctl --user start dns-shuffle-agent.service

echo ""
echo "Done! Agent installed and running."
echo "Logs: journalctl --user -u dns-shuffle-agent -f"
echo "Stop:  systemctl --user stop dns-shuffle-agent"
'''
    return Response(script, mimetype="text/plain")


@app.route("/api/agent/uninstall-script")
def api_agent_uninstall_script():
    script = '''#!/bin/bash
set -e
INSTALL_DIR="/opt/dns-shuffle-agent"

echo "DNS Shuffle Agent Uninstaller"

systemctl --user stop dns-shuffle-agent 2>/dev/null || true
systemctl --user disable dns-shuffle-agent 2>/dev/null || true
rm -f ~/.config/systemd/user/dns-shuffle-agent.service
rm -rf "$INSTALL_DIR"
systemctl --user daemon-reload

echo "Done! Agent removed."
'''
    return Response(script, mimetype="text/plain")


@app.route("/api/agent/download")
def api_agent_download():
    agent_path = os.path.join(BASE_DIR, "client_agent.py")
    with open(agent_path, "r") as f:
        content = f.read()
    return Response(content, mimetype="text/plain")


@app.route("/api/agent/stop", methods=["POST"])
def api_agent_stop():
    data = request.get_json()
    ip = data.get("ip")
    port = data.get("port", 3300)
    if not ip:
        return jsonify({"error": "IP required"}), 400
    import urllib.request
    try:
        url = f"http://{ip}:{port}/shutdown"
        req = urllib.request.Request(url, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            pass
        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"error": str(e)}), 502


@socketio.on("connect")
def handle_connect():
    logger.info("Client connected via Socket.IO")
    try:
        emit("dns_update", {
            "results": state["dns_results"],
            "last_check": state["last_check"],
            "auto_switch": state["auto_switch"],
            "switch_count": state["switch_count"],
            "history": list(state["history"]),
            "clients": get_all_clients(),
            "auto_client": None,
        })
        logger.info("dns_update emitted successfully")
    except Exception as e:
        logger.error(f"Failed to emit dns_update: {e}")


@socketio.on("disconnect")
def handle_disconnect():
    pass


def start_scheduler():
    scheduler = BackgroundScheduler()
    scheduler.add_job(run_dns_check, "interval", seconds=CHECK_INTERVAL, id="dns_check")
    scheduler.start()
    logger.info(f"Scheduler started — checking DNS every {CHECK_INTERVAL}s")
    return scheduler


if __name__ == "__main__":
    logger.info("DNS Shuffle server starting...")
    run_dns_check()
    start_scheduler()
    socketio.run(app, host="0.0.0.0", port=WEB_PORT, debug=False, allow_unsafe_werkzeug=True)
