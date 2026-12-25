# Download

Deciplain is free. Find your computer in this table, then follow the steps on the install page. They start with the
download.

| Your computer | Steps | Only the file |
|---|---|---|
| **Windows** 10 or 11 | [**Install on Windows**](install/windows.md) | [Download](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-windows-x64-experimental-setup.exe) |
| **Mac** with an Apple chip (M1 or newer) | [**Install on macOS**](install/macos.md) | [Download](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-macos-arm64-experimental.dmg) |
| **Mac** with an Intel processor | [**Install on macOS**](install/macos.md) | [Download](https://github.com/Boussenme/deciplain/releases/download/v<version>/Deciplain-<version>-macos-x86_64-experimental.dmg) |
| **Linux** | [**Install on Linux**](install/linux.md) | [Download](https://github.com/Boussenme/deciplain/releases/download/v<version>/deciplain-<version>.tar.gz) |

**Which Mac do I have?** Open the Apple menu at the top left and choose **About This Mac**. "Chip: Apple M…" is an Apple
chip. "Processor: Intel" is Intel.

!!! warning "Windows and Mac versions are new"
    They pass our automatic checks but have had little or no testing on real computers, so you may meet problems. The
    Linux version is the most tested.

**Clicked Download on Windows and nothing happened?** Your browser may be holding the file. Press **Ctrl + J**, find
Deciplain and choose **Keep**. [See how, with a picture](install/windows.md#nothing-happens-when-i-click-download).

You need one file only. Everything below is extra.

## Check the download

**You can skip this.** It is for people who want to be sure that their file is complete and is exactly the one we
published. Every file has a long code, like a fingerprint. If your file gives the same code, it is the right file.

Choose your computer, then copy the command, paste it and press Enter:

=== "Windows"

    In your Downloads folder, click the address bar, type `cmd` and press Enter. Then run:

    ```bat
    certutil -hashfile Deciplain-<version>-windows-x64-experimental-setup.exe SHA256
    ```

    <!-- FILE-CODE windows -->

=== "Mac, Apple chip"

    Open **Terminal** and run:

    ```sh
    shasum -a 256 ~/Downloads/Deciplain-<version>-macos-arm64-experimental.dmg
    ```

    <!-- FILE-CODE mac_arm -->

=== "Mac, Intel"

    Open **Terminal** and run:

    ```sh
    shasum -a 256 ~/Downloads/Deciplain-<version>-macos-x86_64-experimental.dmg
    ```

    <!-- FILE-CODE mac_intel -->

=== "Linux"

    Open a terminal in the folder where the file is. Then run:

    ```sh
    sha256sum deciplain-<version>.tar.gz
    ```

    <!-- FILE-CODE linux -->

If the code is different, delete the file and download it again. If it is still different, do not open it, and
[tell us](https://github.com/Boussenme/deciplain/issues).

## All files

Every version is published on **GitHub Releases**, the only official place to download Deciplain. This website only
links to it.

<!-- RELEASE-DOWNLOADS -->

## For experts

- **Signatures:** the Windows installer is not signed yet, and the Mac app is not signed with an Apple Developer ID or
  notarized. That is why Windows and macOS warn you the first time.
- **Where a file was built:** every file has a build provenance attestation. The release notes give the command to check
  it with the [GitHub CLI](https://cli.github.com/). It shows that GitHub Actions built the file from this repository. It
  does not replace a signature.
- **Limits of the Windows and Mac versions:** see
  [Platform support](reference/platform-support.md#known-limitations-in-010-rc6).
- **Source code:** it is attached to every release. [Contributing](project/contributing.md) explains how to run it.
