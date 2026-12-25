# Install on Windows

!!! warning "Experimental"
    The Windows version is new. It passes our automatic checks, but it has had little testing on real computers.
    **Coding agents do not work on Windows.** If something goes wrong, see [Troubleshooting](../troubleshooting.md#windows).

You need **Windows 10 (version 1809 or later) or Windows 11, 64-bit**. Nothing else to install first.

## Install

1. **Download** the installer:
   [`Deciplain-<version>-windows-x64-experimental-setup.exe`](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-windows-x64-experimental-setup.exe)
2. **Open** the downloaded file.
3. Windows may say **"Windows protected your PC"**, because the installer is not signed yet. Choose **More info**, check
   that the file name is the one above, then choose **Run anyway**.
4. **Follow the steps** in the installer. Leave **Open Deciplain now** ticked and choose **Finish**.

Deciplain opens in its own window. The first time can take up to a minute. Then follow
[First start](../getting-started/first-start.md).

Never turn off SmartScreen, Microsoft Defender or your antivirus to install Deciplain.

That is everything you need. The rest of this page is only for people who want the details.

## Good to know

- **Check the file:** you do not have to, but you can
  [make sure the download is the file we published](../download.md#check-the-download).
- **No administrator rights** are needed. Deciplain is installed for your user only and brings its own copy of Python.
- **The window** uses Microsoft Edge WebView2, which is part of Windows 11 and normally present on Windows 10. Without it,
  Deciplain opens in a browser window (Edge, Chrome, Brave, Chromium, Vivaldi or Firefox) and everything else works the same.
- **What works:** conversation, planning, projects and AI providers. Code written by an AI is checked in a Windows sandbox.
  Coding agents such as Codex and Claude Code cannot run inside that sandbox, so they stay off. See
  [Platform support](../reference/platform-support.md#known-limitations-in-010-rc6).

## Start menu

| Entry | What it does |
|---|---|
| **Deciplain** | Opens Deciplain in its own window. If the window is already open, it comes to the front, signed in again. |
| **Deciplain diagnostics** | Checks what Deciplain needs on this computer and explains how to fix what is missing. Changes nothing, never reads a key, never calls a model. |

## The window

Deciplain has a normal window with its own taskbar button. It remembers its size and position, and **F11** switches
full screen on and off. Links to websites open in your usual browser. Closing the window does not stop projects that
are running: the local server and the background workers continue, and the next start shows their progress.

The first start after updating from 0.1.0-rc.3 or earlier pairs the new window with this computer by itself. Panel
sizes and the last opened project are remembered per window, so they start fresh once. To use a browser window
instead, start Deciplain with `--window browser`.

## Where Deciplain keeps things

| What | Where |
|---|---|
| The application | `%LOCALAPPDATA%\Programs\Deciplain` |
| Projects, settings, history, logs | `%LOCALAPPDATA%\Deciplain\state`, readable only by your Windows account |
| Provider keys and the device secret | Windows Credential Manager → Windows Credentials, generic credentials whose names start with `luna-sol-orchestrator/` |

## Update and uninstall

To update, run the installer of the new release; it closes Deciplain's window and server first and keeps your data. To
uninstall, use **Settings → Apps → Installed apps → Deciplain → Uninstall**. Your projects, settings and keys are
kept. See [Update and uninstall](update-uninstall.md).
