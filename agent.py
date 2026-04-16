#!/usr/bin/env python3
"""
VM Monitoring Agent — Observatory
Runs on target Linux VMs, reports services/ports/logs to the dashboard.
"""
import time
import json
import urllib.request
import urllib.error
import subprocess
import os
import sys
import re
from datetime import datetime

BACKEND_URL = os.environ.get('BACKEND_URL', 'http://127.0.0.1:3010')
VM_TOKEN = os.environ.get('VM_TOKEN', 'YOUR_TOKEN_HERE')
SCAN_INTERVAL = 60   # scan setiap 60 detik (sebelumnya 30)

# ─── HELPERS ───────────────────────────────────────────────

def run_cmd(cmd):
    """Run a shell command safely, return stdout or empty string."""
    try:
        return subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return ''

def http_post(path, data):
    """POST JSON to backend. Returns True on success."""
    url = f"{BACKEND_URL}{path}"
    payload = json.dumps(data).encode('utf-8')
    headers = {
        'Content-Type': 'application/json',
        'X-VM-Token': VM_TOKEN
    }
    req = urllib.request.Request(url, data=payload, headers=headers, method='POST')
    try:
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as e:
        print(f"  [!] POST {path} failed: {e}")
        return False

def http_get(path):
    """GET JSON from backend. Returns parsed data or None."""
    url = f"{BACKEND_URL}{path}"
    headers = {'X-VM-Token': VM_TOKEN}
    req = urllib.request.Request(url, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        return json.loads(resp.read().decode('utf-8'))
    except Exception as e:
        print(f"  [!] GET {path} failed: {e}")
        return None

# ─── PORT DETECTION ────────────────────────────────────────

def get_listening_ports():
    """
    Returns dict: { pid: port, ... } and { process_name: port, ... }
    Tries multiple methods for maximum compatibility.
    """
    pid_to_port = {}
    name_to_port = {}

    # --- Method 1: ss -tlnp ---
    output = run_cmd("ss -tlnp 2>/dev/null")
    if output:
        for line in output.splitlines():
            if 'LISTEN' not in line:
                continue
            port_match = re.search(r':(\d+)\s', line)
            if not port_match:
                continue
            port = port_match.group(1)

            pid_match = re.search(r'pid=(\d+)', line)
            name_match = re.search(r'users:\(\("([^"]+)"', line)

            if pid_match:
                pid_to_port[int(pid_match.group(1))] = int(port)
            if name_match:
                name_to_port[name_match.group(1).lower()] = int(port)

    # --- Method 2: netstat fallback if ss found nothing ---
    if not pid_to_port and not name_to_port:
        output = run_cmd("netstat -tlnp 2>/dev/null")
        if output:
            for line in output.splitlines():
                if 'LISTEN' not in line:
                    continue
                parts = line.split()
                if len(parts) < 7:
                    continue
                port_match = re.search(r':(\d+)$', parts[3])
                if not port_match:
                    continue
                port = int(port_match.group(1))
                pid_prog = parts[6]
                if '/' in pid_prog:
                    pid_str, prog = pid_prog.split('/', 1)
                    if pid_str.isdigit():
                        pid_to_port[int(pid_str)] = port
                    name_to_port[prog.lower()] = port

    return pid_to_port, name_to_port

# Default ports for well-known services
DEFAULT_PORTS = {
    'ssh': 22, 'sshd': 22,
    'nginx': 80, 'apache2': 80, 'httpd': 80,
    'mysql': 3306, 'mariadb': 3306, 'mysqld': 3306,
    'postgresql': 5432, 'redis': 6379, 'redis-server': 6379,
    'docker': 2376, 'mongod': 27017,
    'named': 53, 'bind9': 53,
    'vsftpd': 21, 'proftpd': 21,
    'postfix': 25, 'dovecot': 143,
    'squid': 3128, 'haproxy': 80,
    'cups': 631, 'cockpit': 9090,
}

# Map service name -> process name for matching
PROC_ALIASES = {
    'ssh': 'sshd',
    'mysql': 'mysqld',
    'mariadb': 'mariadbd',
    'postgresql': 'postgres',
    'redis-server': 'redis-server',
    'bind9': 'named',
    'apache2': 'apache2',
}

def find_port_for_service(svc_name, main_pid, pid_to_port, name_to_port):
    """Find the listening port for a given service. Multiple fallback strategies."""
    name_lower = svc_name.lower()

    # Strategy 1: MainPID direct match
    if main_pid and main_pid in pid_to_port:
        return pid_to_port[main_pid]

    # Strategy 2: Check child PIDs
    if main_pid:
        children = run_cmd(f"pgrep -P {main_pid}")
        for line in children.splitlines():
            line = line.strip()
            if line.isdigit():
                cpid = int(line)
                if cpid in pid_to_port:
                    return pid_to_port[cpid]

    # Strategy 3: Process name match from ss/netstat
    proc_name = PROC_ALIASES.get(name_lower, name_lower)
    if proc_name in name_to_port:
        return name_to_port[proc_name]
    if name_lower in name_to_port:
        return name_to_port[name_lower]

    # Strategy 4: Default well-known port
    if name_lower in DEFAULT_PORTS:
        return DEFAULT_PORTS[name_lower]

    return None

# ─── SERVICE DETECTION ─────────────────────────────────────

# Hanya tampilkan layanan yang PENTING / relevan buat user
# Daftar whitelist: hanya service yang ada di sini yang akan dilaporkan
IMPORTANT_SERVICES = {
    # Web servers
    'nginx', 'apache2', 'httpd', 'lighttpd', 'caddy',
    # Database
    'mysql', 'mysqld', 'mariadb', 'postgresql', 'postgres', 'redis', 'redis-server',
    'mongod', 'mongodb', 'memcached',
    # App servers / runtime
    'docker', 'containerd', 'php-fpm', 'php8.1-fpm', 'php8.2-fpm', 'php8.3-fpm',
    'tomcat', 'tomcat9', 'tomcat10', 'gunicorn', 'pm2', 'node',
    # Network / DNS
    'ssh', 'sshd', 'named', 'bind9', 'dnsmasq', 'systemd-resolved',
    'openvpn', 'wireguard', 'strongswan', 'ipsec',
    # Mail
    'postfix', 'dovecot', 'exim4',
    # FTP
    'vsftpd', 'proftpd', 'pure-ftpd',
    # Proxy / Load balancer
    'squid', 'haproxy', 'varnish', 'traefik',
    # Monitoring
    'prometheus', 'grafana-server', 'zabbix-agent', 'zabbix-server', 'telegraf',
    'node-exporter', 'prometheus-node-exporter',
    # Other important
    'cockpit', 'fail2ban', 'ufw', 'firewalld', 'iptables',
    'cron', 'samba', 'smbd', 'nfs-server', 'nfs-kernel-server',
    'elasticsearch', 'kibana', 'logstash', 'rabbitmq-server',
    'gitlab-runner', 'jenkins',
    # VM agent itself
    'log-agent',
}

def get_services():
    """Get list of important systemd services with status and port."""
    if not os.path.exists('/run/systemd/system'):
        print("  [!] Not a systemd system")
        return []

    pid_to_port, name_to_port = get_listening_ports()

    # Get all loaded services
    output = run_cmd("systemctl list-units --type=service --all --no-pager --no-legend")
    if not output:
        print("  [!] systemctl returned empty")
        return []

    services = []
    seen = set()

    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue

        parts = line.split()
        if not parts:
            continue

        svc_unit = None
        for p in parts:
            if '.service' in p:
                svc_unit = p
                break
        if not svc_unit:
            continue

        name = svc_unit.replace('.service', '').lstrip('●').strip()
        if not name or name in seen:
            continue

        # === WHITELIST FILTER ===
        # Hanya laporkan service yang ada di daftar penting
        if name not in IMPORTANT_SERVICES:
            continue

        seen.add(name)

        # Get actual status
        status_out = run_cmd(f"systemctl is-active {name}.service")
        if status_out == 'active':
            svc_status = 'running'
        elif status_out == 'failed':
            svc_status = 'failed'
        else:
            svc_status = 'stopped'

        # Get port only for running services
        port = None
        if svc_status == 'running':
            pid_out = run_cmd(f"systemctl show -p MainPID {name}.service")
            main_pid = None
            if '=' in pid_out:
                try:
                    main_pid = int(pid_out.split('=')[1])
                    if main_pid == 0:
                        main_pid = None
                except ValueError:
                    pass

            port = find_port_for_service(name, main_pid, pid_to_port, name_to_port)

        services.append({
            "name": name,
            "status": svc_status,
            "port": port
        })

    return services

# ─── REGISTRATION ──────────────────────────────────────────

def register():
    """Register services with the backend."""
    services = get_services()
    count_running = sum(1 for s in services if s['status'] == 'running')
    count_ports = sum(1 for s in services if s['port'] is not None)
    print(f"  Detected {len(services)} services ({count_running} running, {count_ports} with ports)")

    ok = http_post('/api/agent/register-services', {"services": services})
    if ok:
        print("  ✓ Registration sent successfully")
    return ok

# ─── LOG STREAMING ─────────────────────────────────────────

# Log level minimum yang ditarik dari journald (6 = INFO)
# Kita tarik sampai INFO, tapi nanti disaring memakai keyword
MIN_LOG_PRIORITY = 6

def get_monitored():
    """Get set of service names to monitor logs for."""
    data = http_get('/api/agent/monitored-services')
    if data and isinstance(data, list):
        return set(data)
    return set()

def send_log(service, level, message):
    """Send a single log entry to backend."""
    http_post('/api/agent/logs', {
        "service": service,
        "level": level,
        "message": str(message)[:2000],
        "timestamp": datetime.utcnow().isoformat() + "Z"
    })

def stream_logs(services, duration=55):
    """
    Stream journalctl logs for given services for `duration` seconds.
    Hanya kirim log level WARN ke atas (priority <= 4).
    """
    if not services:
        return

    since_time = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')

    # --priority=0..6 = ambil emergency sampai info
    cmd = [
        'journalctl', '--since', since_time,
        '-o', 'json', '--no-pager',
        f'--priority=0..{MIN_LOG_PRIORITY}'
    ]
    for s in services:
        cmd.extend(['-u', f'{s}.service'])

    # Wait for logs to accumulate, then read them
    time.sleep(duration)

    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=10)
    except Exception:
        return

    log_count = 0
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
            priority = int(data.get('PRIORITY', 6))
            msg = data.get('MESSAGE', '')
            unit = data.get('_SYSTEMD_UNIT', '')
            svc_name = unit.replace('.service', '')

            if not msg or not svc_name:
                continue

            if len(msg.strip()) < 5:
                continue

            # Klasifikasi Level & Filter Spam
            if priority > 4:
                msg_lower = msg.lower()
                # Upgrade INFO log menjadi WARN jika mengandung keyword bahaya/gagal
                keywords = ('fail', 'error', 'invalid', 'refuse', 'deny', 'denied', 'timeout', 'warn', 'bad', 'disconnect', 'connection closed')
                if any(k in msg_lower for k in keywords):
                    level = 'WARN'
                else:
                    # Skip log INFO yang normal (spam)
                    continue
            else:
                if priority <= 2:
                    level = 'CRITICAL'
                elif priority <= 3:
                    level = 'ERROR'
                else:
                    level = 'WARN'

            send_log(svc_name, level, msg)
            log_count += 1
        except (json.JSONDecodeError, ValueError):
            continue

    if log_count > 0:
        print(f"  Sent {log_count} important log(s)")

# ─── DIAGNOSTIC MODE ───────────────────────────────────────

def diagnostic():
    """Run diagnostics to check what the agent can see."""
    print("="*60)
    print("  AGENT DIAGNOSTIC MODE")
    print("="*60)
    print(f"\n  Backend URL: {BACKEND_URL}")
    print(f"  VM Token:    {VM_TOKEN[:8]}...")
    print(f"  Systemd:     {os.path.exists('/run/systemd/system')}")
    print(f"  Running as:  {run_cmd('whoami')}")

    print("\n--- Port Detection ---")
    pid_to_port, name_to_port = get_listening_ports()
    print(f"  PID->Port mappings:  {len(pid_to_port)}")
    for pid, port in sorted(pid_to_port.items()):
        print(f"    PID {pid:>6} -> port {port}")
    print(f"\n  Name->Port mappings: {len(name_to_port)}")
    for name, port in sorted(name_to_port.items()):
        print(f"    {name:>20} -> port {port}")

    print("\n--- Services (Important Only) ---")
    services = get_services()
    for s in services:
        if s['status'] == 'running':
            port_str = f":{s['port']}" if s['port'] else "  (no port)"
            print(f"  ✓ {s['name']:>30}  {s['status']:>8}  {port_str}")

    print(f"\n  Total: {len(services)} important services")
    print(f"  Running: {sum(1 for s in services if s['status'] == 'running')}")
    print(f"  With ports: {sum(1 for s in services if s['port'])}")

    print("\n--- Backend Connection Test ---")
    ok = http_post('/api/agent/register-services', {"services": services})
    if ok:
        print("  ✓ Backend connection OK!")
    else:
        print("  ✗ Cannot reach backend!")

    print("\n" + "="*60)

# ─── MAIN LOOP ─────────────────────────────────────────────

def main():
    # Check for diagnostic mode
    if len(sys.argv) > 1 and sys.argv[1] == '--diag':
        diagnostic()
        return

    print("="*50)
    print("  Observatory VM Agent")
    print(f"  Backend: {BACKEND_URL}")
    print(f"  User:    {run_cmd('whoami')}")
    print(f"  Mode:    Important services only")
    print(f"  Logs:    WARN/ERROR/CRITICAL only")
    print("="*50)

    # Initial registration with retry
    backoff = 2
    while not register():
        print(f"  Retrying in {int(backoff)}s...")
        time.sleep(backoff)
        backoff = min(backoff * 1.5, 60)

    last_scan = time.time()

    while True:
        now = time.time()

        # Re-scan services periodically
        if now - last_scan > SCAN_INTERVAL:
            print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Scanning services...")
            register()
            last_scan = now

        # Stream logs for monitored services
        monitored = get_monitored()
        if monitored:
            print(f"  Monitoring logs for: {', '.join(sorted(monitored))}")
            stream_logs(monitored, duration=SCAN_INTERVAL)
        else:
            time.sleep(SCAN_INTERVAL)

if __name__ == '__main__':
    main()
