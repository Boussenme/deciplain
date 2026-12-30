# Update and uninstall

**Your projects, settings and keys are kept**, both when you update and when you uninstall.

## Update

To update, install the new version over the old one. Choose your computer:

=== "Windows"

    1. Download the new installer from [Download](../download.md) and open it.
    2. Click through it until **Finish**, as you did the first time.

    It closes Deciplain for you. If Deciplain was working on a project, start that work again in **Settings → Project
    Controls**.

=== "macOS"

    1. Open **Terminal**, paste this and press Enter. It stops Deciplain:

        ```sh
        /Applications/Deciplain.app/Contents/MacOS/Deciplain --stop
        ```

    2. Download the new file from [Download](../download.md) and open it.
    3. Drag **Deciplain** onto **Applications** and choose **Replace**.

=== "Linux"

    Do [step 2 of the install page](linux.md#2-download-and-install-deciplain) again. It always has the newest version.

    If the new version gives you problems, go back to the one before:

    ```sh
    ~/.local/bin/deciplain rollback
    ```

## Uninstall

=== "Windows"

    Open **Settings → Apps → Installed apps**, find **Deciplain** and choose **Uninstall**. On Windows 10 the list is
    called **Apps & features**.

=== "macOS"

    1. Stop Deciplain in **Terminal**:

        ```sh
        /Applications/Deciplain.app/Contents/MacOS/Deciplain --stop
        ```

    2. Move **Deciplain** from Applications to the Bin.

=== "Linux"

    Open a terminal, paste this and press Enter:

    ```sh
    ~/.local/bin/deciplain uninstall
    ```

    - **It says Deciplain is still running:** stop the project in Deciplain first, then try again. Nothing was removed.
    - **It says "No such file or directory":** Deciplain was not installed with `./install.sh`, so there is nothing to
      uninstall. If you run it from a source folder, `python3 -m backend.orchestrator_launcher --stop` in that folder stops
      it, and `python3 -m backend.orchestrator_launcher --remove-desktop-entry` removes its menu entry.

That is everything you need. The rest of this page is only for people who want the details.

## Which version do I have?

- **Windows:** **Settings → Apps → Installed apps**, under Deciplain.
- **macOS:** select Deciplain in Applications and choose **File → Get Info**.
- **Linux:** run `~/.local/bin/deciplain version`.

Deciplain never checks for updates by itself. New versions appear on [Download](../download.md) and on
[GitHub Releases](https://github.com/Boussenme/deciplain/releases), where **Watch → Custom → Releases** sends you a
message for each one.

## How a Linux update works

The installer puts the new version next to the old one and switches to it. Project work that is already running finishes
on the version it started with, so the old version stays installed. `deciplain rollback` returns to the version that was
in use before the last update. Within the 0.1 series, the earlier version can still read your data.

If a project's worker keeps running and you cannot stop it in the app, use
`deciplain cli run stop --project-id <id> --actor <your name>`.

## Removing your data too

If you install Deciplain again later, it finds everything as you left it. If you want to delete your data for good, first
uninstall Deciplain, then delete this folder and these keys yourself. You cannot undo this:

| System | Folder | Keys |
|---|---|---|
| Windows | `%LOCALAPPDATA%\Deciplain` | Credential Manager → Windows Credentials: entries starting with `luna-sol-orchestrator/` |
| macOS | `~/Library/Application Support/Deciplain` | Keychain Access → login: entries named `Luna/Sol Provider Credential …` and `Luna/Sol Trusted Device …` |
| Linux | `~/.local/state/deciplain` | KDE Wallet Manager, Seahorse ("Passwords and Keys") or KeePassXC: entries named `Luna/Sol Provider Credential …` and `Luna/Sol Trusted Device …` |

On every system there is also the hidden folder `.deciplain` in your home folder. It holds the rules of each project.

Your project folders are never removed.
