# Install on macOS

!!! warning "Experimental"
    The macOS version is new. It passes our automatic checks, but it has not been confirmed on real Macs yet. If
    something goes wrong, see [Troubleshooting](../troubleshooting.md#macos).

You need **macOS 11 or later** and one of these browsers: Chrome, Edge, Brave, Chromium, Vivaldi or Firefox. Safari does
not work for Deciplain's window.

## Install

1. **Find your chip:** open **Apple menu → About This Mac**.
2. **Download** the file for it:
    - Apple M1 or later: [`Deciplain-<version>-macos-arm64-experimental.dmg`](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-macos-arm64-experimental.dmg)
    - Intel: [`Deciplain-<version>-macos-x86_64-experimental.dmg`](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-macos-x86_64-experimental.dmg)
3. **Open** the downloaded file and drag **Deciplain** into **Applications**.
4. **Open Deciplain** from Applications. The first time, macOS blocks it, because the app is not signed with Apple yet.
5. **Allow it, once:** open **System Settings → Privacy & Security**, scroll down to the message about Deciplain, choose
   **Open Anyway** and confirm.

Deciplain opens in a browser window and has no icon in the Dock. Then follow
[First start](../getting-started/first-start.md).

That is everything you need. The rest of this page is only for people who want the details.

## Good to know

- **Check the file:** you do not have to, but you can
  [make sure the download is the file we published](../download.md#check-the-download).
- **Nothing else to install.** Deciplain brings its own copy of Python. You do not need Homebrew or Xcode.
- **What works:** conversation, planning, projects and AI providers. Code written by an AI is checked in a macOS sandbox.
  Coding agents are an experiment: no run with a signed-in agent has been tested yet. See
  [Platform support](../reference/platform-support.md#known-limitations-in-010-rc6).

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
| Provider keys and the device secret | Your login Keychain (entries named `Luna/Sol Provider Credential` and `Luna/Sol Trusted Device`) |

## Update and uninstall

To update, quit Deciplain's server (see [Update and uninstall](update-uninstall.md)), then drag the new version into
Applications and replace the old one. To uninstall, move Deciplain from Applications to the Bin. Your projects,
settings and keys are kept.
