# Connected coding accounts

Deciplain can hand bounded coding tasks to coding agents you already use: **Codex**, **Claude Code** and
**Antigravity**. They run with your own accounts. **Connected accounts** (in the sidebar) shows which accounts
Deciplain uses for them.

!!! info "Linux in the published release"
    Coding agents run only inside a verified sandbox. On Linux that sandbox is bubblewrap. In the published release
    (0.1.0-rc.2), coding agents, AI-written code changes and account sign-in from Deciplain are **not available on
    Windows and macOS**. On `main`, not released yet:

    - **macOS** runs coding agents in a Seatbelt sandbox with internet access only (experimental). Sign-in uses the
      link-and-code sign-in in Terminal; the browser sign-in stays Linux-only. Claude Code's sign-in runs inside the
      same sandbox, so it is kept in the account's private folder instead of your Keychain (see
      [Sandboxes](../reference/sandboxes.md#signing-in-to-claude-code-on-macos)). For Claude Code, connect a
      separate account: "this computer's sign-in" is in your Keychain, which Deciplain does not read.
    - **Windows** still refuses coding agents: Codex and Claude Code cannot run in its AppContainer sandbox (see
      [Sandboxes](../reference/sandboxes.md#why-windows-refuses-coding-agents)). Accounts can be signed in to, but no
      agent runs.

    See [Platform support](../reference/platform-support.md).

## Accounts belong to you, not to a project

The accounts are yours, and they are shared by all projects. A project's **Permissions & Agents** only decide whether
that project may use these tools at all.

## Signing in

1. Install the agent's own command-line tool from its official page. `deciplain doctor` links to each page.
   Deciplain never installs these tools for you.
2. In **Connected accounts**, choose **Connect and sign in** (or **Sign in** for an existing account). Sign-in uses
   that tool's own official sign-in, usually in your browser. Deciplain never sees your password or tokens.
3. Choose **Check sign-in** to confirm the account and read which models it offers.

Sign-in tokens stay in the tool's own files, in a private folder that only the agent's sandboxed runs can see.
Deciplain never reads, copies or shows them.

## Rules Deciplain follows

- **Only you switch accounts.** Deciplain never changes accounts on its own, not even when a quota runs out.
- **Never during work.** Switching and disconnecting are paused while work is in progress, so running tasks keep the
  account they started with. Each run records which account it used.
- **No carry-over.** A provider session that belongs to one account is never resumed under another.
- **No quota tricks.** Deciplain does not bypass provider quotas and does not turn a subscription into a general API.

Use only accounts that you are allowed to use under each provider's terms.

## How a coding task runs

1. The Architect assigns a bounded task.
2. The agent works on a **private copy** of the project inside the sandbox. It cannot see your keyring, your desktop
   session or files outside that copy.
3. Deciplain runs the project's own tests on the result in a **second sandbox, with no network**.
4. Only if the tests pass, and only within the paths you allowed, is the change applied to your project.

The Architect reviews every result before the next step.
