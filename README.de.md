[English](README.md) · **Deutsch**

# PinguinDrive

**Einsteigerfreundlicher Linux-Boot-Stick-Ersteller & USB-Formatierer – für Linux (GTK4 + Libadwaita) und Windows (Portable `.exe`).**

PinguinDrive führt Linux-Einsteiger Schritt für Schritt von der Auswahl eines passenden Linux-Systems bis zum geprüften bootfähigen USB-Stick – und macht den USB-Stick danach mit einem Klick wieder normal für Windows, Mac & Linux nutzbar.

Erstellt von **Martin Kurka ([DoctorxCH](https://github.com/DoctorxCH/PinguinDrive))** · [☕ Buy Me a Coffee](https://buymeacoffee.com/doctorxch)

---

## Funktionen

- **Schritt 1 – Linux-System auswählen:** Verständliche Übersicht beliebter Systeme (*Linux Mint Cinnamon* für Windows-Umsteiger, *Fedora Workstation*, *Ubuntu LTS*, *Zorin OS*, *Bazzite* für Gaming, *Linux Mint XFCE* für ältere PCs oder *Eigene ISO*). Ein Klick öffnet direkt die offizielle Download-Seite.
- **Schritt 2 – Heruntergeladene ISO automatisch finden:** Durchsucht deinen `Downloads`-Ordner automatisch nach `.iso`/`.img`-Dateien, erlaubt manuelle Auswahl und optionale SHA-256-Prüfung.
- **Schritt 3 – Sicherer Boot-Stick mit Prüfung:** Blendet interne Systemfestplatten (`C:`, `/`, `/boot`, `/home`) strikt aus, damit nichts versehentlich gelöscht werden kann. Schreibt mit Live-Geschwindigkeit und prüft die Daten per SHA-256.
- **Schritt 4 – Eingebaute Boot-Hilfe für Dummies:** Beruhigt (*Windows wird beim Start vom USB-Stick noch NICHT gelöscht!*) und zeigt eine übersichtliche Tabelle der Boot-Menü-Tasten (Lenovo, HP, Dell, ASUS, Acer, MSI, Gigabyte, Apple).
- **1-Klick USB-Stick wiederherstellen / formatieren:** Löst das klassische Problem *„Nach der Linux-Installation zeigt Windows auf meinem 32-GB-Stick nur noch 4 MB an“* mit einem Klick (**exFAT**, **FAT32**, **ext4** unter Linux oder **NTFS** unter Windows).
- **Zwei passende Versionen:**
  - **Linux:** Native **GTK4 + Libadwaita**-App (Installation ohne `sudo`; fragt erst beim Schreiben/Formatieren per `pkexec` nach Berechtigung).
  - **Windows:** Eigenständige **Portable `.exe`** (keine Installation & kein Python nötig; fragt erst beim Schreiben/Formatieren per UAC nach Admin-Rechten).
- **Zweisprachig (DE / EN):** Sprache jederzeit über den Flaggen-Button in der Kopfleiste umschaltbar.

---

## Nutzung unter Windows (Portable `.exe`)

1. Lade `PinguinDrive-Windows-Portable.exe` unter [GitHub Releases](https://github.com/DoctorxCH/PinguinDrive/releases) (oder aus den GitHub-Actions-Artefakten) herunter.
2. Starte `PinguinDrive-Windows-Portable.exe` per Doppelklick – keine Installation nötig!
3. Folge den 4 Schritten zum Boot-Stick oder wechsle jederzeit zum Tab **Stick formatieren**.

*(Selbst unter Windows bauen: `pip install -r packaging/windows/requirements-windows.txt && python packaging/windows/build_portable.py`)*

---

## Installation unter Linux (ohne `sudo`)

### Voraussetzungen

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

### Option A: ZIP von GitHub herunterladen (ohne `git`)
1. Öffne [https://github.com/DoctorxCH/PinguinDrive](https://github.com/DoctorxCH/PinguinDrive).
2. Klicke auf **Code → Download ZIP** und entpacke den Ordner.
3. Öffne im entpackten Ordner ein Terminal und starte:
   ```bash
   ./install.sh
   ```

### Option B: Installation per Git
```bash
git clone https://github.com/DoctorxCH/PinguinDrive.git
cd PinguinDrive
./install.sh
```

Deinstallation unter Linux:
```bash
./uninstall.sh
```

---

## Projekt unterstützen

Wenn dir PinguinDrive beim Einstieg in Linux geholfen hat, freue ich mich sehr über einen Kaffee:

<a href="https://buymeacoffee.com/doctorxch">
  <img src="src/pinguin_drive/assets/buymeacoffee_qr.png" alt="Buy Me a Coffee QR-Code" width="130" />
</a>

[☕ Buy Me a Coffee](https://buymeacoffee.com/doctorxch)

---

## Autor & Lizenz

- **Autor:** Martin Kurka ([DoctorxCH](https://github.com/DoctorxCH))
- **Fehler melden & Ideen:** [GitHub Issues](https://github.com/DoctorxCH/PinguinDrive/issues)
- **Lizenz:** MIT License (siehe [LICENSE](LICENSE))
