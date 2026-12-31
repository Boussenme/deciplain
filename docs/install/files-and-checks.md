# All files and checks

**You do not need this page to install Deciplain.** It is for people who want an older version, or who want to check a
file themselves.

## Check the download

This is for people who want to be sure that their file is complete and is exactly the one we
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

## Signatures and source code

- **Signatures:** the Windows installer is not signed yet, and the Mac app is not signed with an Apple Developer ID or
  notarized. That is why Windows and macOS warn you the first time.
- **Where a file was built:** every file has a build provenance attestation. The release notes give the command to check
  it with the [GitHub CLI](https://cli.github.com/). It shows that GitHub Actions built the file from this repository. It
  does not replace a signature.
- **Limits of the Windows and Mac versions:** see
  [Platform support](../reference/platform-support.md#known-limitations-in-010-rc11).
- **Source code:** it is attached to every release. [Contributing](../project/contributing.md) explains how to run it.
