import subprocess
import time
import dns.resolver
from config import DNS_SERVERS, DNS_TEST_DOMAIN, DNS_TEST_TIMEOUT


def test_dns_server(ip, domain=None):
    """Test a single DNS server and return response time in ms."""
    try:
        resolver = dns.resolver.Resolver()
        resolver.nameservers = [ip]
        resolver.timeout = DNS_TEST_TIMEOUT
        resolver.lifetime = DNS_TEST_TIMEOUT

        target = domain or DNS_TEST_DOMAIN
        start = time.monotonic()
        resolver.resolve(target, "A")
        elapsed_ms = round((time.monotonic() - start) * 1000, 2)
        return {"status": "ok", "response_time": elapsed_ms}
    except dns.resolver.NoAnswer:
        return {"status": "no_answer", "response_time": None}
    except dns.resolver.NXDOMAIN:
        return {"status": "nxdomain", "response_time": None}
    except dns.resolver.Timeout:
        return {"status": "timeout", "response_time": None}
    except Exception as e:
        return {"status": "error", "response_time": None, "error": str(e)}


def test_all_dns(domain=None):
    """Test all DNS servers concurrently and return sorted results."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    results = {}
    with ThreadPoolExecutor(max_workers=len(DNS_SERVERS)) as executor:
        futures = {}
        for name, server in DNS_SERVERS.items():
            future = executor.submit(test_dns_server, server["primary"], domain)
            futures[future] = name

        for future in as_completed(futures):
            name = futures[future]
            result = future.result()
            server = DNS_SERVERS[name]
            results[name] = {
                "name": name,
                "primary": server["primary"],
                "secondary": server["secondary"],
                "region": server["region"],
                "priority": server["priority"],
                "status": result["status"],
                "response_time": result["response_time"],
            }

    sorted_results = sorted(
        results.values(),
        key=lambda x: (x["response_time"] is None, x["response_time"] or float("inf")),
    )
    return sorted_results


def get_active_connection():
    """Get the active NetworkManager connection name."""
    try:
        output = subprocess.check_output(
            ["nmcli", "-t", "-f", "NAME,DEVICE", "con", "show", "--active"],
            text=True,
        )
        for line in output.strip().split("\n"):
            if line:
                name = line.split(":")[0]
                return name
        return None
    except Exception:
        return None


def get_current_dns():
    """Read current system DNS configuration."""
    try:
        connection = get_active_connection()
        if not connection:
            return {"error": "No active connection found"}

        output = subprocess.check_output(
            ["nmcli", "-t", "-f", "IP4.DNS", "con", "show", connection],
            text=True,
        )
        dns_servers = []
        for line in output.strip().split("\n"):
            if line and line.startswith("IP4.DNS"):
                ip = line.split(":")[-1]
                if ip:
                    dns_servers.append(ip)

        return {
            "connection": connection,
            "dns_servers": dns_servers,
        }
    except Exception as e:
        return {"error": str(e)}


def set_dns(primary, secondary=None):
    """Set DNS servers via NetworkManager and restart the connection."""
    connection = get_active_connection()
    if not connection:
        return {"success": False, "error": "No active connection found"}

    dns_value = primary
    if secondary:
        dns_value = f"{primary} {secondary}"

    try:
        subprocess.run(
            ["nmcli", "con", "mod", connection, "ipv4.dns", dns_value],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["nmcli", "con", "up", connection],
            check=True,
            capture_output=True,
            text=True,
        )
        return {"success": True, "connection": connection, "dns": dns_value}
    except subprocess.CalledProcessError as e:
        return {"success": False, "error": e.stderr or str(e)}


def restart_network():
    """Restart NetworkManager service."""
    try:
        subprocess.run(
            ["systemctl", "restart", "NetworkManager"],
            check=True,
            capture_output=True,
            text=True,
        )
        return {"success": True}
    except subprocess.CalledProcessError as e:
        return {"success": False, "error": e.stderr or str(e)}
