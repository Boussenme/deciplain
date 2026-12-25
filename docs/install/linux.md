# Install on Linux

Three short steps. You need a computer with a 64-bit Intel or AMD processor.

## 1. Install what Deciplain needs

Copy the line for your system, paste it into a terminal and press Enter. It asks for your password. Nothing appears
while you type the password; that is normal.

**Debian 12 or newer, Ubuntu 24.04 or newer**, and systems based on them

```sh
sudo apt install python3 python3-venv python3-dbus bubblewrap git wget
```

**Fedora 42 or newer**

```sh
sudo dnf install python3 python3-dbus bubblewrap git wget
```

**Arch Linux** (not tested yet)

```sh
sudo pacman -S python python-dbus bubblewrap git wget
```

## 2. Install Deciplain

Copy all four lines together, paste them into the terminal and press Enter:

```sh
wget https://github.com/Boussenme/deciplain/releases/download/v<version>/deciplain-<version>.tar.gz
tar -xzf deciplain-<version>.tar.gz
cd deciplain-<version>
./install.sh
```

Wait until it says **Deciplain <version> is installed**.

## 3. Open Deciplain

Open **Deciplain** from your applications menu, like any other app. If you do not see it, log out and in again. Then follow [First start](../getting-started/first-start.md).

## If something does not work

Run this. It lists what is missing and how to fix it, and it changes nothing:

```sh
~/.local/bin/deciplain doctor
```

See also [Troubleshooting](../troubleshooting.md).

That is everything you need. The rest of this page is only for people who want the details.

## Good to know

- **Download with a browser instead:** get
  [`deciplain-<version>.tar.gz`](https://github.com/Boussenme/deciplain/releases/download/v<version>/deciplain-<version>.tar.gz),
  open a terminal in your downloads folder and run the last three lines of step 2.
- **Check the file:** you do not have to, but you can
  [make sure the download is the file we published](../download.md#check-the-download).
- **What step 1 installs:** Python 3.11 or newer, access to your system's password store, bubblewrap (the sandbox that
  keeps AI-written code away from your files), git and wget.
- **Browser:** Deciplain opens its window with Chrome, Chromium, Brave, Edge, Vivaldi or Firefox.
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

## Where Deciplain keeps things

| What | Where |
|---|---|
| Projects, settings, history, browser profile, logs | `$XDG_STATE_HOME/deciplain` (normally `~/.local/state/deciplain`), mode 0700 |
| Provider keys and the device secret | The Secret Service keyring: KDE Wallet, GNOME Keyring or KeePassXC (entries named `Luna/Sol Provider Credential` and `Luna/Sol Trusted Device`) |

## From a source checkout

A source checkout has no built interface. `./install.sh` builds it when Node.js 18 or newer (`npm`) is installed;
otherwise use a release archive. To run from a checkout without installing, see
[Contributing](../project/contributing.md).

## What has been verified

On fresh Debian 13, Debian 12, Ubuntu 24.04 and Fedora 42 systems (x86-64, as an ordinary user with a session
keyring, from the release archive), and on a Debian 13 KDE Plasma desktop. The details are in
[Platform support](../reference/platform-support.md).
