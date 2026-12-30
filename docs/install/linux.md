# Install on Linux

You need a computer with a 64-bit Intel or AMD processor. Most computers have one.

**First, open the app called Terminal.** You will copy commands from this page into it:

- **Copy:** click the small copy button at the right of each grey box.
- **Paste:** press **Ctrl + Shift + V** in the terminal, then press **Enter**.

## 1. Prepare your computer

Deciplain uses a few small programs. This installs them. Copy **only the line for your Linux**:

**Debian 12 or newer, Ubuntu 24.04 or newer**, and systems based on them

```sh
sudo apt install python3 python3-venv python3-dbus python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 bubblewrap git wget
```

**Fedora 42 or newer**

```sh
sudo dnf install python3 python3-dbus python3-gobject gtk3 webkit2gtk4.1 bubblewrap git wget
```

**Arch Linux** (not tested yet)

```sh
sudo pacman -S python python-dbus python-gobject gtk3 webkit2gtk-4.1 bubblewrap git wget
```

- It asks for the **password of your computer**. You see nothing while you type it; that is normal. Press Enter.
- If it asks whether to continue, type **y** and press Enter.

## 2. Download and install Deciplain

Copy these four lines together, paste them and press Enter:

```sh
wget https://github.com/Boussenme/deciplain/releases/download/v<version>/deciplain-<version>.tar.gz
tar -xzf deciplain-<version>.tar.gz
cd deciplain-<version>
./install.sh
```

They download Deciplain, unpack it and install it. It is finished when you see
**Deciplain <version> is installed**. You can then close the terminal.

## 3. Open Deciplain

Open your applications menu, search for **Deciplain** and click it. If it is not there, log out of your computer and log
in again.

That is everything you need. Next: [First start](../getting-started/first-start.md) shows what to click.

## If something does not work

Paste this in the terminal. It tells you what is missing and how to fix it. It changes nothing:

```sh
~/.local/bin/deciplain doctor
```

If that does not help, see [Troubleshooting](../troubleshooting.md).

The rest of this page is only for people who want the details.

## Good to know

- **Download with a browser instead:** get
  [`deciplain-<version>.tar.gz`](https://github.com/Boussenme/deciplain/releases/download/v<version>/deciplain-<version>.tar.gz),
  open a terminal in your downloads folder and run the last three lines of step 2.
- **Check the file:** you do not have to, but you can
  [make sure the download is the file we published](files-and-checks.md#check-the-download).
- **What step 1 installs:** Python 3.11 or newer, access to your system's password store, bubblewrap (the sandbox that
  keeps AI-written code away from your files), the desktop window engine, git and wget.
- **Desktop window:** Deciplain uses GTK and the system WebKitGTK engine installed in step 1. When the engine is unavailable, Deciplain can open in Chrome,
  Chromium, Brave, Edge, Vivaldi or Firefox. You can explicitly choose the browser with `deciplain --window browser`.
- **Password store:** your keys are kept in KDE Wallet, GNOME Keyring or KeePassXC. Most desktops already have one.
- **Coding agents** are optional: install Codex, Claude Code or Antigravity yourself and sign in with your own account.
- Deciplain is installed for your user only. Installing, updating and uninstalling never touch your projects or
  settings.

## What the installer does

It checks your system, downloads the Python packages Deciplain uses (this needs the internet), adds Deciplain to your
applications menu and installs the `deciplain` command.

The installer writes only these paths:

| Path | Contents |
|---|---|
| `~/.local/share/deciplain/versions/<version>/` | The application and its Python environment |
| `~/.local/share/deciplain/current`, `previous` | The version in use, and the one before it |
| `~/.local/bin/deciplain` | The command |
| `~/.local/share/applications/luna-sol-orchestrator.desktop`, `~/.local/share/icons/hicolor/*/apps/deciplain.*` | Menu entry and icons |
| `~/.local/share/applications/*-127.0.0.1__-Default.desktop` | A hidden entry that gives the window its icon (since 0.1.0-rc.7) |

## Where Deciplain keeps things

| What | Where |
|---|---|
| Projects, settings, history, browser profile, logs | `$XDG_STATE_HOME/deciplain` (normally `~/.local/state/deciplain`), mode 0700 |
| The rules of each project: what its coding tools may change, and how the work is checked | `~/.deciplain` |
| Provider keys and the device secret | The Secret Service keyring: KDE Wallet, GNOME Keyring or KeePassXC (entries named `Luna/Sol Provider Credential` and `Luna/Sol Trusted Device`) |

## From a source checkout

A source checkout has no built interface. `./install.sh` builds it when Node.js 18 or newer (`npm`) is installed;
otherwise use a release archive. To run from a checkout without installing, see
[Contributing](../project/contributing.md).

## What has been verified

On fresh Debian 13, Debian 12, Ubuntu 24.04 and Fedora 42 systems (x86-64, as an ordinary user with a session
keyring, from the release archive), and on a Debian 13 KDE Plasma desktop. The details are in
[Platform support](../reference/platform-support.md).
