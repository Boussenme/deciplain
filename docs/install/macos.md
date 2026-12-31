# Install on macOS

You need **macOS 11 or later**. On macOS 14 or later, Deciplain can open its own window using the system WebKit engine.
On macOS 11–13, or if that window cannot start, Deciplain uses Chrome, Edge, Brave, Chromium, Vivaldi or Firefox.

This is an early version. It passes our automatic checks, but nobody has confirmed it on a real Mac yet, so you may meet
problems.

## Install

1. **Find out which Mac you have.** Click the Apple menu at the top left, then **About This Mac**. It shows "Chip: Apple
   M…" or "Processor: Intel".
2. **Download the file for your Mac:**

    [Mac with an Apple chip](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-macos-arm64-experimental.dmg){ .dp-get }
    [Mac with an Intel processor](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-macos-x86_64-experimental.dmg){ .dp-get }

3. **Open the file.** It is in your **Downloads** folder. A window opens: drag **Deciplain** onto **Applications**.
4. **Open Deciplain** from your Applications folder. The first time, your Mac blocks it, because the app is not signed with
   Apple yet. Close the message.
5. **Allow it, only once.** Open **System Settings → Privacy & Security**, scroll down to the message about Deciplain,
   click **Open Anyway** and confirm.

Open Deciplain again from Applications. With its own window open, use the Dock to switch back to it.

That is everything you need. Next: [First start](../getting-started/first-start.md) shows what to click.

If something does not work, see [Troubleshooting](../troubleshooting.md#macos). The rest of this page is only for people
who want the details.

## Good to know

- **Check the file:** you do not have to, but you can
  [make sure the download is the file we published](files-and-checks.md#check-the-download).
- **Nothing else to install.** Deciplain brings its own copy of Python. You do not need Homebrew or Xcode.
- **What works:** conversation, planning, projects and AI providers. Code written by an AI is checked in a macOS sandbox.
  Coding agents are an experiment: no run with a signed-in agent has been tested yet. See
  [Platform support](../reference/platform-support.md#known-limitations-in-010-rc10).

## Diagnostics

To check what Deciplain needs on this Mac, open **Terminal** and run:

```sh
/Applications/Deciplain.app/Contents/MacOS/Deciplain doctor
```

It changes nothing, never reads a key and never calls a model, so its output is safe to share in an issue.

## Where Deciplain keeps things

| What | Where |
|---|---|
| The application | `/Applications/Deciplain.app` |
| Projects, settings, history, logs | `~/Library/Application Support/Deciplain/state`, readable only by you |
| The rules of each project: what its coding tools may change, and how the work is checked | `~/.deciplain` |
| Provider keys and the device secret | Your login Keychain (entries named `Luna/Sol Provider Credential` and `Luna/Sol Trusted Device`) |

## Update and uninstall

To update, quit Deciplain's server (see [Update and uninstall](update-uninstall.md)), then drag the new version into
Applications and replace the old one. To uninstall, move Deciplain from Applications to the Bin. Your projects,
settings and keys are kept.
