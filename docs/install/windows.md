# Install on Windows

You need **Windows 10 or Windows 11**, 64-bit. Most computers have this. There is nothing else to install.

This is an early version. It passes our automatic checks, but few people have used it so far, so you may meet problems.

## Install

1. **Download Deciplain:**

    [Download for Windows](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-windows-x64-experimental-setup.exe){ .dp-get }

    Nothing seems to happen? [Your browser may be holding the file](#nothing-happens-when-i-click-download).

2. **Open the file.** It is in your **Downloads** folder, unless you chose another place. Its name starts with
   **Deciplain** and ends with **setup**.
3. **A blue window appears: "Windows protected your PC".** It means that Windows does not know this new app
   yet, not that it found a virus. Click the small words **More info**. Check that the name starts with **Deciplain**,
   then click **Run anyway**.

    ![The blue window. The words "More info" are under the text; the only button is "Don't run".](../assets/windows/blue-window.png){ width="360" }

4. **Click through the installer:** choose **I accept the agreement**, then click **Next**, **Install** and
   **Finish**. Leave **Open Deciplain now** ticked.

Deciplain opens in its own window. The first time can take up to a minute. Later, open it from the **Start menu**.

That is everything you need. Next: [First start](../getting-started/first-start.md) shows what to click.

## If something does not work

### Nothing happens when I click Download

The browser has probably downloaded the file, but is waiting for you to say that you want it. Often the only sign is a
small orange mark on the download arrow at the top:

![The top of the browser. The download arrow has a small orange warning mark.](../assets/windows/browser-warning-sign.png){ width="446" }

1. Press **Ctrl + J**. The list of your downloads opens.
2. Find Deciplain in the list. Click **Keep**. In Microsoft Edge it is behind the three dots **(...)**. If it asks again,
   choose **Show more**, then **Keep anyway**.
3. Click **Show in folder** (or the folder picture) to see where the file is, and open it there.

Not in the list? Click Download again, or try another browser.

### Nothing happens when I open the file

Windows normally shows the blue window within a few seconds. If you see nothing at all:

1. **Look behind your other windows.** Make them small, or press **Windows key + D**.
2. **Check that the file is complete.** Right-click it and choose **Properties**. The size must be about 20 MB. If it is
   smaller, delete it and download it again.
3. **Look in your antivirus.** It may have stopped the file without a message. In Windows Security, open **Virus &
   threat protection**, then **Protection history**. Other antivirus programs have a similar list. If Deciplain is there,
   [tell us](https://github.com/Boussenme/deciplain/issues) which program it was and what it said.

### The blue window says "SmartScreen can't be reached right now"

Windows could not ask Microsoft about the file, usually because of the internet connection. If you downloaded the file
from this website, click **Run**.

### Deciplain is installed, but does not open

- Wait one minute, then try again from the Start menu.
- Still nothing? Open the Start menu and click **Deciplain diagnostics**. It tells you what is missing and how to fix it.
  It changes nothing.
- More help: see [Troubleshooting](../troubleshooting.md#windows).

Never turn off SmartScreen, Microsoft Defender or your antivirus to install Deciplain.

The rest of this page is only for people who want the details.

## Good to know

- **Check the file:** you do not have to, but you can
  [make sure the download is the file we published](files-and-checks.md#check-the-download).
- **Exact versions:** Windows 10 version 1809 or later, or Windows 11, on a 64-bit Intel or AMD processor.
- **No administrator rights** are needed. Deciplain is installed for your user only and brings its own copy of Python.
- **The window** uses Microsoft Edge WebView2, which is part of Windows 11 and normally present on Windows 10. Without it,
  Deciplain opens in a browser window (Edge, Chrome, Brave, Chromium, Vivaldi or Firefox) and everything else works the same.
- **What works:** conversation, planning, projects and AI providers. Code written by an AI is checked in a Windows sandbox.
  Coding agents such as Codex and Claude Code cannot run inside that sandbox, so they stay off. See
  [Platform support](../reference/platform-support.md#known-limitations-in-010-rc10).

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
| The rules of each project: what its coding tools may change, and how the work is checked | `%USERPROFILE%\.deciplain` |
| Provider keys and the device secret | Windows Credential Manager → Windows Credentials, generic credentials whose names start with `luna-sol-orchestrator/` |

## Update and uninstall

To update, run the installer of the new release; it closes Deciplain's window and server first and keeps your data. To
uninstall, use **Settings → Apps → Installed apps → Deciplain → Uninstall**. Your projects, settings and keys are
kept. See [Update and uninstall](update-uninstall.md).
