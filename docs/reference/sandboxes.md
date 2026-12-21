# Sandboxes

Deciplain runs two kinds of untrusted programs: **code a model wrote**, which runs while the project's tests check
it, and **coding agents** (Codex, Claude Code, Antigravity), which edit a private copy of your project. Both run only
inside an operating-system sandbox that Deciplain has just checked. If the check fails, nothing runs: there is no
weaker fallback and no "run anyway" switch.

## What each system uses

| | Linux | Windows | macOS |
|---|---|---|---|
| Model-written code | bubblewrap | AppContainer inside a Job Object | Seatbelt (`sandbox-exec`) |
| Coding agents | bubblewrap | Designed, **not enabled** | Designed, **not enabled** |
| Checked before every run | Yes | Yes | Yes |

The Windows and macOS sandboxes for model-written code are on `main` only and **not in a published release yet**: the
0.1.0-rc.2 installers refuse model-written code on Windows and macOS. So far they have passed only on GitHub's hosted
machines (*CI* evidence, see [Platform support](platform-support.md)).

## Model-written code

Every verification copies the project into a disposable folder and runs the project's own tests there. Inside the
sandbox the code:

- has **no network**, neither the internet nor services on your computer;
- **cannot read your files**, only the project copy, which is read-only;
- can write only to a private temporary folder that is deleted afterwards;
- cannot inspect, signal or control your other programs, including Deciplain;
- gets an empty environment: no keys, tokens or settings of yours;
- runs with time, memory and process limits, and everything it started ends with the run.

A second, in-process guard stops generated code at the moment it tries to start a program, use the network or load
native code, unless the project's verification contract allows it. The operating-system sandbox stays in place even
when the contract allows these things.

### Linux: bubblewrap

New user, network, process and mount namespaces; only `/usr` (read-only), the project copy and an empty `/tmp`;
all capabilities dropped; `prlimit` resource limits.

### Windows: AppContainer and Job Object

- **A new AppContainer for every run**, with no capabilities. Windows refuses network connections to it, including
  to services on the same computer, and it can open only objects that name its own identity (or all apps, as
  Windows' system folders do). Each run's folders get an access entry for that run's identity alone; the profile is
  deleted after the run, and the uninstaller removes any profile an interrupted run left behind.
- **The Python runtime** is opened to Deciplain's sandboxes through one capability that only they hold, the
  approach Chromium uses for its own sandbox. This adds one read-only access entry to Deciplain's runtime folder.
- **Private folders work inside.** Python on Windows gives a folder created with `mode=0o700` (as
  `tempfile.mkdtemp` does) an access list that names only your user, which an AppContainer cannot use. Inside the
  sandbox such a folder takes the access list of the run's own private folder instead.
- **A Job Object** ends every process of the run when the run ends or Deciplain stops, limits the number of
  processes, memory per process and CPU time, and blocks the clipboard, desktop switching, global atoms and system
  settings.

Before each verification a probe runs in exactly this sandbox and must show that it is in an AppContainer at low
integrity inside the job, cannot connect to a local or internet address, cannot read or list a test file in your
user folders, cannot write to the project copy, the runtime or your folders, cannot open Deciplain's process, and
sees only the environment variables Deciplain set.

### macOS: Seatbelt

`sandbox-exec` with a deny-by-default profile that allows reading the system's libraries, the Python runtime, the
project copy and the guard; writing only the run's temporary folder; starting only the runtime and the programs in
`/usr/bin` and `/bin`; no network of any kind; signals and process information only inside the same sandbox. Each
run gets its own process group, which is ended on time-out and after the run. Limits: CPU time, file size, open
files, no core dumps.

The same kind of probe runs before every verification.

**Differences from Linux, stated plainly:**

- macOS does not enforce a memory limit or a per-run process limit the way Linux does, and a process that starts a
  new session could outlive the run (it still has no network and no files).
- There is no private loopback network. On Linux the sandbox has its own, and on Windows an AppContainer may talk to
  itself; on macOS, allowing `localhost` would also reach the services running on your computer. So a project whose
  own tests start a local server (for example an HTTP server on `127.0.0.1`) fails verification on macOS, with the
  test named, instead of being given that access.
`sandbox-exec` is marked deprecated by Apple but is enforced by the same kernel sandbox Apple's own apps use; if a
future macOS removes it, the probe fails and model-written code stops running there.

## Coding agents

Coding agents differ from model-written code in two ways: they need the internet (to reach their own service) and
their own sign-in files. On Linux, bubblewrap gives an agent the network, its program folder (read-only), a private
copy of the project, an output folder and an isolated home that contains only its sign-in files; your home folder,
keys and other projects are hidden.

On Windows and macOS the design is the same, built on the sandboxes above:

- Windows: an AppContainer with only the `internetClient` capability (internet, but no local services), the agent's
  program folder through a read-only capability, and access entries for the project copy, the output folder and an
  isolated sign-in folder; the same Job Object.
- macOS: a Seatbelt profile that adds outgoing network connections, the agent's program folder (read-only) and the
  same three folders.

They stay **disabled** until they have been tested with the real agents on real computers. That test signs in to an
agent account, which Deciplain's automated checks never do. Until then, Deciplain refuses to start coding agents on
Windows and macOS, as before.
