# Observatory VM Agent

This is the lightweight Python agent for the **Observatory VM Monitoring Dashboard**. It runs directly on your target Linux instances (Ubuntu, Debian, CentOS, AlmaLinux, etc.) to discover running services, monitor their ports, and securely stream system logs back to your main dashboard.

## Kelebihan (Advantages)
- **Sangat Ringan (Ultra-Lightweight):** Ditulis menggunakan library bawaan Python tanpa perlu instalasi via `pip` (zero external dependencies).
- **Zero Configuration:** Otomatis mendeteksi *systemd service* penting yang berjalan di server (Web server, DB, dll) tanpa perlu mengatur konfigurasi file list satu per satu.
- **Efisiensi Trafik & Cerdas Filter:** Berbeda dengan agent log lain, ia tidak sembarangan menspam seluruh log ke server. Ia secara pintar memfilter log untuk memprioritaskan warning, error/critical, atau info yang mengandung kata kunci masalah (seperti "fail", "deny"), sehingga luar biasa hemat bandwidth jaringan.
- **Koneksi Tahan Banting:** Otomatis *retry* menggunakan exponential backoff jika koneksi ke backend terputus.

## Estimasi Konsumsi Resource (RAM & CPU)
Karena script ini didesain se-minimalis mungkin tanpa memori leaks dari framework log engine yang berat (seperti Logstash atau Elastic Beat), beban yang digunakan sangatlah minimalis:
- **RAM / Memori:** Sekitar **10 MB hingga 15 MB** berjalan idle di background.
- **CPU:** Umumnya `< 1%`. Karena program per-60 detik baru menjalankan scanning cepat, dan memanggil subprocess ringan seperti `journalctl` & `ss`/`netstat`.

---

## Cara Setup di Dalam VM Target

Ikuti panduan berikut ini untuk menginstal agent di VM yang ingin Anda monitor. 

### 1. Salin File Agent
Pertama pastikan file konfigurasi agent dibawa ke VM target Anda. Jika mengupload manual, cukup sediakan dua buah file saja: **`agent.py`** dan **`install.sh`**. 
Jika memakai GIT:
```bash
git clone https://github.com/username-anda/nama-repo-kamu.git
cd nama-repo-kamu/agent
```

### 2. Jalankan Installer sebagai Root
Akses sistem sebagai **root** atau gunakan mode `sudo`. Ganti URL dengan halaman/IP Dashboard Node.js (Backend) Anda, serta letakkan Token unik VM Anda.

**Format**
```bash
sudo bash install.sh <BACKEND_URL> <VM_TOKEN>
```

**Contoh**
```bash
sudo bash install.sh http://dashboard.monitoring-saya.com ab12cd34-56ef-789g-token-unikmu
```

### 3. Verifikasi Instalasi
Script akan memindahkannya menjadi daemon Service Systemd bernama `log-agent.service`. Anda dapat mengeceknya dengan cara:

```bash
# Cek apakah running (aktif)
systemctl status log-agent.service

# Cek log agent real-time jika mau troubleshooting
journalctl -u log-agent.service -f
```

---

## Tips / Mode Diagnostik
Jika Anda ingin mengetes kapabilitas deteksi port dari agen di sebuah VM dengan aman (tanpa instalasi):
```bash
python3 agent.py --diag
```
Ini akan memunculkan secara rinci port mapping mana saja yang terdeteksi dan service mana yang sedang aktif.
