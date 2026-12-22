**English** · [Deutsch](README.de.md)

# PinguinDrive

**Beginner-friendly Linux Boot USB Creator & USB Drive Formatter — for Linux (GTK4 + Libadwaita) and Windows (Portable `.exe`).**

PinguinDrive guides newcomers step by step from choosing a Linux distribution to creating a verified bootable USB stick — and also restores USB sticks back to full capacity afterwards.

Created by **Martin Kurka ([DoctorxCH](https://github.com/DoctorxCH/PinguinDrive))** · [☕ Buy Me a Coffee](https://buymeacoffee.com/doctorxch)

---

## Key Features

- **Step 1 — Pick Your Linux System:** Curated beginner-friendly list (*Linux Mint Cinnamon*, *Fedora Workstation*, *Ubuntu LTS*, *Zorin OS*, *Bazzite Gaming*, *Linux Mint XFCE* for older PCs, or *Custom ISO*). Clicking a distro opens its official download page.
- **Step 2 — Auto-Detect Downloaded ISO:** Automatically scans your `Downloads` folder for `.iso`/`.img` files, lets you browse manually, and calculates optional SHA-256 checksums.
- **Step 3 — Safe USB Flashing with Verification:** Strictly hides internal system drives (`C:`, `/`, `/boot`, `/home`) so you can never overwrite your PC by mistake. Writes with live speed/progress and verifies written data via SHA-256.
- **Step 4 — Built-in Boot Guide:** Shows reassuring Live-Mode tips (*Windows is not deleted when booting from USB!*) and a manufacturer boot-menu key table (Lenovo, HP, Dell, ASUS, Acer, MSI, Gigabyte, Apple).
- **1-Click USB Stick Restore / Format:** Fixes the classic *"My 32 GB USB stick only shows 4 MB on Windows after installing Linux"* problem by cleanly re-partitioning and formatting as **exFAT**, **FAT32**, **ext4** (Linux), or **NTFS** (Windows).
- **Two Native Versions:**
  - **Linux:** Native **GTK4 + Libadwaita** app (no `sudo` for install; uses `pkexec` on demand only when flashing/formatting).
  - **Windows:** Standalone **Portable `.exe`** (no installation or Python required; asks for UAC admin rights only when flashing/formatting).
- **Bilingual UI (EN / DE):** Switch languages anytime via the flag button in the HeaderBar.

---

## How to Use on Windows (Portable `.exe`)

1. Download `PinguinDrive-Windows-Portable.exe` from the [GitHub Releases](https://github.com/DoctorxCH/PinguinDrive/releases) (or GitHub Actions artifacts).
2. Double-click `PinguinDrive-Windows-Portable.exe` — no installation required!
3. Follow the 4 steps to create your Linux boot stick or switch to **Format / Restore Stick** anytime.

*(To build the portable `.exe` yourself on Windows: `pip install -r packaging/windows/requirements-windows.txt && python packaging/windows/build_portable.py`)*

---

## How to Install on Linux (No `sudo` Required)

### System Requirements

- **Fedora Workstation:**
  ```bash
  sudo dnf install python3-gobject gtk4 libadwaita exfatprogs dosfstools
  ```
- **Ubuntu / Debian / Linux Mint:**
  ```bash
  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 exfatprogs dosfstools
  ```
- **Arch Linux:**
  ```bash
  sudo pacman -S python-gobject gtk4 libadwaita exfatprogs dosfstools
  ```

### Option A: Download ZIP from GitHub (no `git` required)
1. Open [https://github.com/DoctorxCH/PinguinDrive](https://github.com/DoctorxCH/PinguinDrive).
2. Click **Code → Download ZIP** and extract it.
3. Open a terminal in the extracted folder and run:
   ```bash
   ./install.sh
   ```

### Option B: Install via Git
```bash
git clone https://github.com/DoctorxCH/PinguinDrive.git
cd PinguinDrive
./install.sh
```

To uninstall on Linux:
```bash
./uninstall.sh
```

---

## Support the Project

If PinguinDrive helped you get started with Linux, you can support development with a coffee:

<a href="https://buymeacoffee.com/doctorxch">
  <img src="src/pinguin_drive/assets/buymeacoffee_qr.png" alt="Buy Me a Coffee QR Code" width="130" />
</a>

[☕ Buy Me a Coffee](https://buymeacoffee.com/doctorxch)

---

## Author & License

- **Author:** Martin Kurka ([DoctorxCH](https://github.com/DoctorxCH))
- **Bug Reports & Ideas:** [GitHub Issues](https://github.com/DoctorxCH/PinguinDrive/issues)
- **License:** MIT License (see [LICENSE](LICENSE))
