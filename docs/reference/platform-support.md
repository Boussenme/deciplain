# Platform support

Deciplain says a platform is supported only after it has been verified on real computers. Each feature's evidence is
kept in four separate kinds, and **only the last one counts as verification**:

| Evidence | Meaning |
|---|---|
| Simulated | Unit tests on Linux that imitate the other system |
| Emulated | Run under an emulation layer (for Windows: Wine), not the real system |
| CI | Run automatically on GitHub's hosted Windows or macOS machines, on every change |
| Real device | Run on a real desktop computer of that system, by a person, from the published installer |

## Status

| Platform | Status | What you get |
|---|---|---|
| Linux x86-64 (Debian 12 and 13, Ubuntu 24.04, Fedora 42) | **Release candidate** | Everything, including coding agents in a bubblewrap sandbox |
| Windows 10 and 11, 64-bit | **Experimental** | Conversation, planning, projects, permissions and AI providers. No coding agents and no AI-written code changes. |
| macOS 11 or later, Apple Silicon and Intel | **Experimental** | Same as Windows |

An *experimental* build has passed the automated CI checks but has not been verified on real desktops. Release notes
say which checks each build passed.

## Features by platform

| Feature | Linux | Windows | macOS |
|---|---|---|---|
| Conversation, planning, projects, providers | Yes | Experimental | Experimental |
| Keys in the system keyring | Secret Service | Credential Manager | login Keychain |
| Owner-only data folder | POSIX permissions | Protected access lists | POSIX permissions |
| Launcher pairing with peer check | Unix socket | Named pipe | Unix socket |
| Background project workers | Yes | Experimental | Experimental |
| Folder dialog, notifications | Yes | Experimental | Experimental |
| AI-written code changes | bubblewrap sandbox | **Not available** in 0.1.0-rc.2; on the development branch: AppContainer and Job Object (CI) | **Not available** in 0.1.0-rc.2; on the development branch: Seatbelt (CI) |
| Coding agents | bubblewrap sandbox | **Not available** (designed, not enabled) | **Not available** (designed, not enabled) |
| Coding-agent sign-in from Deciplain | Yes | Not available | Not available |

## How Windows and macOS are checked

On every change, GitHub's free hosted Windows and macOS machines run:

- the platform tests;
- the security mechanism checks;
- on Windows, a build of the installer, followed by a silent install, start, status, stop and uninstall, checking
  that your data folder is kept;
- on macOS (Apple Silicon and Intel), a build of the app and disk image, then the app from the disk image is started,
  checked and stopped.

On the development branch, these checks also run:

- the sandbox for model-written code, with its isolation probe and the same attack cases as on Linux;
- on Windows, an update installed over a running copy and an uninstall while it runs, checking that no process or
  sandbox profile is left and that your data is kept; on macOS, a newer copy that replaces a running one;
- the full test suite, reported test by test, and a measurement of start-up time, memory and response times on all
  three systems.

For 0.1.0-rc.2, all of these passed on GitHub's hosted machines (Windows Server 2025, macOS 15). No real-device
report exists yet.

On Windows, the security mechanism checks cover:

- inherited access to the data folder;
- the owner-only local pairing channel and its first-instance rule;
- credential isolation;
- the lifecycle of background processes;
- the refusal to run sandboxed features without a sandbox.

These checks are *CI* evidence. A platform moves from experimental to supported only after:

1. a person has installed the published build on a real desktop;
2. the security checks have passed there;
3. the desktop experience (window, sign-in, folder dialog, providers, uninstall) has been confirmed.

The release notes will say when that happens.

## Help verify

If you run Windows or macOS, you can help. Install the experimental build and report what worked and what did not
in a GitHub issue. Include the diagnostics output: **Deciplain diagnostics** on Windows, or `Deciplain doctor` on
macOS.
