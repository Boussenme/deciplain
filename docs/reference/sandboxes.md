# Sandboxes

Deciplain runs two kinds of untrusted programs: **code a model wrote**, which runs while the project's tests check
it, and **coding agents** (Codex, Claude Code, Antigravity), which edit a private copy of your project. Both run only
inside an operating-system sandbox that Deciplain has just checked. If the check fails, nothing runs: there is no
weaker fallback and no "run anyway" switch.

## What each system uses

| | Linux | Windows | macOS |
|---|---|---|---|
| Model-written code | bubblewrap | AppContainer inside a Job Object | Seatbelt (`sandbox-exec`) |
| Coding agents | bubblewrap | AppContainer with internet only, in a Job Object (**experimental**) | Seatbelt with internet only (**experimental**) |
| Checked before every run | Yes | Yes | Yes |

The Windows and macOS sandboxes are on `main` only and **not in a published release yet**: the 0.1.0-rc.2 installers
refuse model-written code and coding agents on Windows and macOS. So far they have passed only on GitHub's hosted
machines (*CI* evidence, see [Platform support](platform-support.md)). The coding-agent sandbox has passed there only
with a stand-in agent. No real Codex or Claude Code run has been tested on a real Windows or macOS computer yet.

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
run gets its own process group, which is ended on time-out and after the run. Limits enforced by the kernel: CPU
time, file size, open files, no core dumps, and the number of processes.

The same kind of probe runs before every verification.

**Differences from Linux, stated plainly:**

- **Memory is limited by Deciplain, not by the kernel.** macOS refuses memory limits for ordinary programs. Deciplain
  reads the memory of every process of the run four times a second and ends the whole run when one uses more than
  2 GiB (the limit Windows uses). Between two readings a process can briefly use more.
- **The process limit counts all your processes.** macOS limits processes per user, not per run, so a run may start
  at most 64 more processes than you had when it began.
- **Every process of a run ends with it**, also one that started a new session to leave the run's process group:
  Deciplain finds it by its sandbox, whose rules are the only ones that name the run's private folder.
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

On Windows and macOS the agent is started by a small trusted launcher that is part of Deciplain. The launcher builds
the sandbox, runs the agent in it, and passes the agent's output back unchanged. When the agent ends, when you cancel
it, or when Deciplain itself stops, every process of the run ends.

- **Windows:** a new AppContainer with the `internetClient` capability. It allows the internet; Windows refuses
  connections to services on your computer and on your local network. The agent's program folder is opened through a
  read-only capability that only Deciplain's agent sandboxes hold. The project copy, the output folder and the
  agent's sign-in folder are opened to that run alone and closed again afterwards. A Job Object with limits suited to
  a long run (more processes and memory than for model-written code, no per-process CPU limit) ends everything when
  the run ends.
- **macOS:** the Seatbelt profile for model-written code, plus outgoing connections, name lookups and certificate
  checks. Connections to your own computer stay refused, including through its network address. Seatbelt cannot tell
  other machines on your local network from the internet, so unlike Windows it does not refuse those. The agent's
  program folder is readable but not writable.

In both, the agent cannot read your files, your keychain or Credential Manager, or Deciplain's own processes and
settings. It gets no environment variables of yours, and its home is a private folder of the run.

Before the first agent run, a probe goes through the same launcher. It must show that the probe cannot connect to
your computer or local network, cannot read or list your files, cannot change the agent's program folder, cannot stop
Deciplain, and inherits nothing from your environment. Otherwise no agent runs. Deciplain never runs an agent outside
a sandbox: the unsandboxed mode used by Linux test harnesses is refused on every other system.

What was checked, on GitHub's hosted Windows and macOS machines:

| | Windows (AppContainer, internetClient) | macOS (Seatbelt, agent profile) |
|---|---|---|
| Internet: name lookup, connection, TLS | Works | Works |
| Your computer (loopback, IPv4 and IPv6) | Refused | Refused |
| Your computer's own network address | Refused | Refused |
| Your user folder | Refused | Refused |
| A test password stored in Credential Manager or the login Keychain | Refused | Refused |

This is **experimental**. A stand-in agent passed these checks, but signing in to a real agent account is something
Deciplain's automated checks never do. So no real Codex or Claude Code run has been tested on a real Windows or macOS
computer yet. Known open questions for that test:

- Claude Code on macOS keeps its sign-in in the login Keychain, which the sandbox cannot reach. Until it can use a
  sign-in file there, expect it to report that it is not signed in. Deciplain then refuses to start it rather than
  open the keychain to it.
- On Windows, an agent installed with npm (`codex.cmd`) is started through the Node.js command that its shim names.
  Other command scripts are refused.
