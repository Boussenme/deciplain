# Install on Windows

!!! warning "Experimental"
    The Windows build passes Deciplain's automated checks on GitHub's Windows machines, but it has not yet been
    verified on real Windows desktops. Conversation, planning, projects and AI providers work. In the published
    release (0.1.0-rc.2), coding agents and AI-written code changes are **not available on Windows**, because
    Deciplain never runs them without a verified sandbox. The source code on `main` already adds a sandbox for
    AI-written code, not in an installer yet. Coding agents stay off on Windows, also on `main`: Codex and Claude
    Code cannot run inside Deciplain's Windows sandbox. See [Platform support](../reference/platform-support.md).

## What you need

- Windows 10 (version 1809 or later) or Windows 11, 64-bit.
- A Chromium-family browser for the app window. Microsoft Edge is already part of Windows; Chrome, Brave, Chromium
  and Vivaldi work too. Firefox works with its own clean profile.
- Nothing else. The installer includes its own private copy of Python. You do not need to install Python, Node.js
  or any developer tools, and you do not need administrator rights.

## Install

1. Open the [Download](../download.md) page and download
   `Deciplain-<version>-windows-x64-experimental-setup.exe` from GitHub Releases.
2. Optional, recommended: [check the download](../download.md#check-the-download) against `SHA256SUMS.txt`.
3. Run the installer. The installer is not code-signed yet, so **Windows SmartScreen** may show "Windows protected
   your PC". Choose **More info**, check that the file name is the one you downloaded from the official GitHub
   Releases page, then choose **Run anyway**. This allows only this one file. Never turn off SmartScreen, Microsoft
   Defender or your antivirus to install Deciplain.
4. Read the licence and the experimental-build notes, and choose **Install**. Deciplain installs for your user only,
   in `%LOCALAPPDATA%\Programs\Deciplain`.
5. Leave **Open Deciplain now** ticked and choose **Finish**.

Deciplain starts its local server and opens its window. Continue with [First start](../getting-started/first-start.md).

## Start menu

| Entry | What it does |
|---|---|
| **Deciplain** | Opens Deciplain. If its local server is already running, it signs the window in again. |
| **Deciplain diagnostics** | Checks what Deciplain needs on this computer and explains how to fix what is missing. Changes nothing, never reads a key, never calls a model. |

## Where Deciplain keeps things

| What | Where |
|---|---|
| The application | `%LOCALAPPDATA%\Programs\Deciplain` |
| Projects, settings, history, logs | `%LOCALAPPDATA%\Deciplain\state`, readable only by your Windows account |
| Provider keys and the device secret | Windows Credential Manager → Windows Credentials, generic credentials whose names start with `luna-sol-orchestrator/` |

## Update and uninstall

To update, run the installer of the new release; it closes Deciplain's server first and keeps your data. To
uninstall, use **Settings → Apps → Installed apps → Deciplain → Uninstall**. Your projects, settings and keys are
kept. See [Update and uninstall](update-uninstall.md).
