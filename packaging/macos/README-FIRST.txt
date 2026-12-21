Deciplain for macOS is experimental

1. Drag Deciplain into the Applications folder.
2. The app is not yet signed with an Apple Developer ID, so the first time macOS will refuse to open it.
   Open System Settings > Privacy & Security, scroll down, and click "Open Anyway" next to the message about
   Deciplain. You only need to do this once.
3. Deciplain opens its window in Google Chrome, Microsoft Edge, Brave, Chromium or Firefox. Safari cannot be used
   for the app window.

What is not available on macOS yet: running coding agents and applying AI-written code changes (they need a sandbox,
and Deciplain never runs them without one), and signing in to coding-agent accounts from Deciplain.

Your projects, settings and history are kept in ~/Library/Application Support/Deciplain, and your keys in the
macOS Keychain. Removing the app keeps them.

Documentation: https://deciplain.boussen.me
