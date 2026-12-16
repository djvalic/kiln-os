#!/usr/bin/env python3
"""The main OS's content ID (board/common/post-build.sh, last step; read by
S99ad5x-booted: docs/boot-slots.md, "Boot confirmation").

usage: content_id.py TARGET

sha256 over every file and link in TARGET, sorted by path: a file's path,
mode and sha256, a link's path and target (directories, owners and times
not). /etc/ad5x-release (its own line of the release key) and
/etc/kiln-content-id itself are left out. Its first 16 hex digits go into
TARGET/etc/kiln-content-id and are printed. Two builds with the same
/etc/ad5x-release but other files get other IDs, so the boot confirmation
checks the second one as a new release. Steps after it (a printer's own
post-build script, the image's packing) aren't in it.
"""
import hashlib
import os
import stat
import sys

SKIP = ("./etc/ad5x-release", "./etc/kiln-content-id")


def content_id(target):
    h = hashlib.sha256()
    paths = []
    for root, dirs, files in os.walk(target):
        names = files + [d for d in dirs
                         if os.path.islink(os.path.join(root, d))]
        for n in names:
            full = os.path.join(root, n)
            paths.append("./" + os.path.relpath(full, target))
    for rel in sorted(paths):
        if rel in SKIP:
            continue
        full = os.path.join(target, rel)
        st = os.lstat(full)
        if stat.S_ISLNK(st.st_mode):
            h.update(("%s l %s\n" % (rel, os.readlink(full))).encode())
        elif stat.S_ISREG(st.st_mode):
            f = hashlib.sha256()
            with open(full, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    f.update(chunk)
            h.update(("%s %o %s\n" % (rel, stat.S_IMODE(st.st_mode),
                                      f.hexdigest())).encode())
    return h.hexdigest()[:16]


def main(argv):
    if len(argv) != 1 or not os.path.isdir(argv[0]):
        sys.stderr.write(__doc__.split("\n\n")[1] + "\n")
        return 2
    cid = content_id(argv[0])
    with open(os.path.join(argv[0], "etc", "kiln-content-id"), "w") as f:
        f.write(cid + "\n")
    print("post-build: content ID " + cid)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
