import os

# --- SCRIPT INSTALLER OTOMATIS ---
# Script ini akan membuat semua file Python yang dibutuhkan untuk demo.

files = {
    "rules.conf": """tcp,8081,Terdeteksi Percobaan Akses Mencurigakan ke Firewall""",

    "server.py": """import socket
import threading
import datetime

SERVICE_PORT = 8080
ALERT_PORT = 9999
LISTEN_ADDR = '0.0.0.0'  # Diubah ke 0.0.0.0 agar bisa mendengar dari firewall external
ANNOUNCE_FILE = "announcements.txt"

def write_announce(text):
    ts = datetime.datetime.now().isoformat()
    line = f"{ts} | {text}\\n"
    print("[ANNOUNCE]", line.strip())
    try:
        with open(ANNOUNCE_FILE, "a") as f:
            f.write(line)
    except Exception as e:
        print("[!] Gagal tulis announcement:", e)

def listen_for_alerts():
    alert_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    alert_sock.bind((LISTEN_ADDR, ALERT_PORT))
    print(f"[*] SERVER: Siap menerima ALERT di UDP {ALERT_PORT}")
    while True:
        try:
            data, addr = alert_sock.recvfrom(2048)
            pesan = data.decode().strip()
            print(f"\\n[!!!] ALERT DITERIMA DI SERVER dari {addr}: {pesan}")
            write_announce(f"ALERT dari IDS: {pesan}")
        except Exception as e:
            print("[!] Error menerima alert:", e)

def handle_client(conn, addr):
    identity = f"{addr[0]}:{addr[1]}"
    print(f"[+] SERVER: koneksi diterima dari {identity}")
    try:
        conn.send(b"Selamat Datang di Server! (connection persistent)\\n")
        while True:
            data = conn.recv(1024)
            if not data:
                write_announce(f"Client {identity} disconnected / logout")
                break
    except Exception as e:
        print(f"[SERVER] error handling {identity}: {e}")
        write_announce(f"Client {identity} disconnected (error)")
    finally:
        try:
            conn.close()
        except:
            pass

def start_server():
    t = threading.Thread(target=listen_for_alerts, daemon=True)
    t.start()
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((LISTEN_ADDR, SERVICE_PORT))
    server_sock.listen(10)
    print(f"[*] SERVER berjalan di {LISTEN_ADDR}:{SERVICE_PORT}")
    try:
        while True:
            client_sock, addr = server_sock.accept()
            thr = threading.Thread(target=handle_client, args=(client_sock, addr), daemon=True)
            thr.start()
    except KeyboardInterrupt:
        print("\\n[!] SERVER dimatikan oleh user")
    finally:
        server_sock.close()

if __name__ == "__main__":
    start_server()
""",

    "firewall.py": """import socket
import threading
import select
import datetime

# --- KONFIGURASI PENTING ---
LISTEN_ADDR = '0.0.0.0'      # Dengarkan dari semua arah (Termasuk Attacker)
FIREWALL_PORT = 8081
SERVER_ADDR = '127.0.0.1'    # <--- GANTI INI JADI IP WEBSERVER ASLI DI UBUNTU ROUTER
SERVER_PORT = 8080

CONTROL_PORT = 10000   
IDS_NOTIFY_PORT = 11000 
IDS_ADDR = ('127.0.0.1', IDS_NOTIFY_PORT)
BLACKLIST = set() 

def control_listener():
    ctrl = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ctrl.bind(('127.0.0.1', CONTROL_PORT))
    print(f"[*] FIREWALL control listening on UDP {CONTROL_PORT}")
    while True:
        data, addr = ctrl.recvfrom(2048)
        try:
            cmd = data.decode().strip()
            if cmd.startswith("BLOCK"):
                _, identity = cmd.split(None, 1)
                BLACKLIST.add(identity)
                print(f"[FIREWALL] Menambahkan BLOCK: {identity}")
            elif cmd.startswith("UNBLOCK"):
                _, identity = cmd.split(None,1)
                BLACKLIST.discard(identity)
                print(f"[FIREWALL] Menghapus BLOCK: {identity}")
        except Exception as e:
            print(f"[FIREWALL] Control parse error: {e}")

def notify_ids(identity):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.sendto(f"INCOMING {identity}".encode(), IDS_ADDR)
        s.close()
    except Exception as e:
        print("[FIREWALL] Gagal notify IDS:", e)

def relay(src_sock, dst_sock):
    try:
        sockets = [src_sock, dst_sock]
        while True:
            r, _, _ = select.select(sockets, [], [], 0.5)
            if not r:
                continue
            for s in r:
                data = s.recv(4096)
                if not data:
                    return
                if s is src_sock:
                    dst_sock.sendall(data)
                else:
                    src_sock.sendall(data)
    except Exception:
        pass
    finally:
        try: src_sock.close() 
        except: pass
        try: dst_sock.close() 
        except: pass

def handle_conn(client_sock, client_addr):
    identity = f"{client_addr[0]}:{client_addr[1]}"
    notify_ids(identity)
    if identity in BLACKLIST:
        print(f"[FIREWALL] Menolak koneksi dari {identity} (BLACKLISTED)")
        try: client_sock.close()
        except: pass
        return
    try:
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.connect((SERVER_ADDR, SERVER_PORT))
    except Exception as e:
        print(f"[FIREWALL] Gagal connect ke server ({SERVER_ADDR}): {e}")
        client_sock.close()
        return
    t = threading.Thread(target=relay, args=(client_sock, server_sock), daemon=True)
    t.start()

def start_firewall():
    t = threading.Thread(target=control_listener, daemon=True)
    t.start()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((LISTEN_ADDR, FIREWALL_PORT))
    sock.listen(50)
    print(f"[*] FIREWALL listening on {LISTEN_ADDR}:{FIREWALL_PORT} --> Proxy ke {SERVER_ADDR}")
    try:
        while True:
            client_sock, client_addr = sock.accept()
            thr = threading.Thread(target=handle_conn, args=(client_sock, client_addr), daemon=True)
            thr.start()
    except KeyboardInterrupt:
        print("\\n[FIREWALL] Dimatikan user")
    finally:
        sock.close()

if __name__ == "__main__":
    start_firewall()
""",

    "RuleGuardian.py": """import socket
import datetime
import threading

LOGFILE = "alerts.log"
ANNOUNCE_FILE = "announcements.txt"
FIREWALL_CTRL_ADDR = ('127.0.0.1', 10000)
SERVER_ALERT_PORT = 9999
SERVER_ADDR = '127.0.0.1' 
IDS_NOTIFY_PORT = 11000
THRESHOLD = 5

rules = []
PACKET_COUNTS = {}
BLACKLISTED = set()

def load_rules():
    rs = []
    try:
        with open('rules.conf', 'r') as f:
            for line in f:
                p = line.strip().split(',')
                if len(p) >= 3: rs.append({'proto': p[0], 'port': int(p[1]), 'msg': ','.join(p[2:])})
    except: pass
    return rs

def log_alert(text):
    line = f"{datetime.datetime.now()} | {text}\\n"
    print(line.strip())
    try:
        with open(LOGFILE, 'a') as f: f.write(line)
    except: pass

def send_block(identity):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(f"BLOCK {identity}".encode(), FIREWALL_CTRL_ADDR)
    s.close()

def send_alert_server(identity, reason):
    # Kirim alert ke server (opsional, server mungkin beda mesin jadi butuh IP Server asli jika mau dipakai)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.sendto(f"PENYUSUP! {identity} | {reason}".encode(), (SERVER_ADDR, SERVER_ALERT_PORT))
    except: pass
    finally: s.close()

def process_incoming(identity):
    PACKET_COUNTS.setdefault(identity, 0)
    PACKET_COUNTS[identity] += 1
    count = PACKET_COUNTS[identity]
    if count == 1:
        log_alert(f"Percobaan tunggal dari {identity}")
    if count >= THRESHOLD and identity not in BLACKLISTED:
        BLACKLISTED.add(identity)
        log_alert(f"SERANGAN dari {identity} (count={count}) -> BLOCK")
        send_block(identity)
        send_alert_server(identity, "Repeated Connection Attempts")

def udp_listener():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('127.0.0.1', IDS_NOTIFY_PORT))
    print(f"[*] IDS Monitor di UDP {IDS_NOTIFY_PORT}")
    while True:
        data, _ = s.recvfrom(2048)
        try:
            txt = data.decode().strip()
            if txt.startswith("INCOMING"):
                process_incoming(txt.split(None, 1)[1])
        except: pass

if __name__ == "__main__":
    rules = load_rules()
    print(f"[*] RuleGuardian START. Threshold={THRESHOLD}")
    udp_listener()
""",

    "attacker2.py": """import socket
import time

# --- KONFIGURASI ATTACKER ---
FIREWALL_IP = "127.0.0.1"   # <--- GANTI INI DI NODE ATTACKER (JADI IP ROUTER/FIREWALL)
FIREWALL_PORT = 8081
MAX_TRIES = 20
DELAY = 0.2

def attack():
    print(f"[*] Attacker: Menyerang {FIREWALL_IP}:{FIREWALL_PORT}")
    count = 0
    for i in range(MAX_TRIES):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.5)
            res = s.connect_ex((FIREWALL_IP, FIREWALL_PORT))
            count += 1
            if res == 0:
                print(f"[ATTACK] Try {count}: Berhasil tembus.")
                s.close()
            else:
                print(f"[ATTACK] Try {count}: DITOLAK/RESET.")
        except Exception as e:
            print(f"[ATTACK] Error: {e}")
        time.sleep(DELAY)
    print("Serangan selesai.")

if __name__ == "__main__":
    attack()
"""
}

print("--- Memulai Instalasi Project Security ---")
for filename, content in files.items():
    try:
        with open(filename, "w") as f:
            f.write(content)
        print(f"[OK] {filename} berhasil dibuat.")
    except Exception as e:
        print(f"[FAIL] Gagal membuat {filename}: {e}")

print("\\n--- SELESAI ---")
print("Panduan Singkat:")
print("1. Di Webserver: Jalankan 'python3 server.py'")
print("2. Di UbuntuRouter: Edit firewall.py (Ganti SERVER_ADDR ke IP Webserver), lalu jalankan firewall.py & RuleGuardian.py")
print("3. Di Attacker: Edit attacker2.py (Ganti FIREWALL_IP ke IP Router), lalu jalankan.")