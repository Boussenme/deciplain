"""Runs the virtual machine until Windows shuts itself down; keeps a screenshot whenever the screen changes."""
import hashlib, json, pathlib, socket, subprocess, sys, time

LIMIT = 115 * 60
shots = pathlib.Path("out/screens"); shots.mkdir(parents=True, exist_ok=True)
run = lambda *a: subprocess.run(a, check=True)
run("qemu-img", "create", "-q", "-f", "qcow2", "disk.qcow2", "50G")
run("truncate", "-s", "1G", "results.img")
subprocess.run(["sfdisk", "-q", "results.img"], input=b"2048,,c\n", check=True)
run("mkfs.vfat", "-F", "32", "-n", "RESULTS", "--offset", "2048", "results.img", str((1024 - 1) * 1024))

vm = subprocess.Popen([
    "qemu-system-x86_64", "-machine", "q35,accel=kvm", "-cpu", "host", "-smp", "4", "-m", "8G", "-rtc", "base=utc",
    "-device", "ich9-ahci,id=sata",
    "-drive", "file=disk.qcow2,if=none,id=d0,cache=unsafe,discard=unmap", "-device", "ide-hd,drive=d0,bus=sata.0,bootindex=1",
    "-drive", "file=results.img,format=raw,if=none,id=d1", "-device", "ide-hd,drive=d1,bus=sata.1",
    "-drive", "file=win10.iso,media=cdrom,readonly=on,if=none,id=c0", "-device", "ide-cd,drive=c0,bus=sata.2,bootindex=2",
    "-drive", "file=guest.iso,media=cdrom,readonly=on,if=none,id=c1", "-device", "ide-cd,drive=c1,bus=sata.3",
    "-netdev", "user,id=n0", "-device", "e1000e,netdev=n0", "-vga", "std", "-display", "none",
    "-usb", "-device", "usb-tablet", "-qmp", "unix:qmp.sock,server=on,wait=off"])
time.sleep(3)
q = socket.socket(socket.AF_UNIX); q.settimeout(30); q.connect("qmp.sock"); f = q.makefile("rw")
f.readline()


def cmd(name, **args):
    f.write(json.dumps({"execute": name, "arguments": args}) + "\n"); f.flush()
    while True:
        r = json.loads(f.readline())
        if "return" in r or "error" in r:
            return r


cmd("qmp_capabilities")
start, last = time.time(), None
while vm.poll() is None and time.time() - start < LIMIT:
    p = shots / f"{int(time.time() - start):05d}s_{time.strftime('%H%M%S', time.gmtime())}.png"
    try:
        r = cmd("screendump", filename=str(p.resolve()), format="png")
        if "error" in r:
            print(r, flush=True)
        elif (h := hashlib.sha256(p.read_bytes()).digest()) == last:
            p.unlink()
        else:
            last = h
    except (OSError, ValueError):
        break
    time.sleep(8)
try:
    vm.wait(60)
except subprocess.TimeoutExpired:
    vm.kill()
    print("Windows did not finish in time", flush=True)
    sys.exit(1)
print(f"Windows shut down after {int(time.time() - start)} s, exit {vm.returncode}")
