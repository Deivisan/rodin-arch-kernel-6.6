#!/usr/bin/env python3
"""Assemble one private, history-free Wave 1 tree from verified local objects.

This is a maintainer/export operation, never part of a runner build. No
working directory from a donor, donor history, credential or remote is copied.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import build

ROOT = build.HERE.parents[2]
CORE = "kernel-6.6"
NAME = "6.6.166-wave1"
IDENTITY = ".rodin-wave1.json"


def git(repo, *args, data=None, objects=None):
    env = dict(PATH=os.environ["PATH"], LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0")
    if objects:
        env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = os.pathsep.join(objects)
    for key in ("AUTHOR", "COMMITTER"):
        env.update({f"GIT_{key}_NAME": "Rodin Wave1", f"GIT_{key}_EMAIL": "wave1@invalid",
                    f"GIT_{key}_DATE": "2026-12-28T00:00:00+00:00"})
    return subprocess.run(["git", "--no-replace-objects", "-C", str(repo),
                           "-c", "core.hooksPath=/dev/null", "-c", "pack.threads=2",
                           "-c", "pack.window=0", *args], input=data, env=env, check=True,
                          stdout=subprocess.PIPE).stdout


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def inputs():
    pins = build.pins()
    for name, expected in pins["inputs_sha256"].items():
        require(build.sha(build.HERE / name) == expected, "input mismatch: " + name)
    projects = build.projects()
    require(len(projects) == len({p["path"] for p in projects}) == 37, "project set")
    require(pins["wave1"]["profile"] == NAME, "wrong profile")
    return projects, pins["wave1"]


def source_check(repo, spec):
    for path, digest in spec["effective_sha256"].items():
        f = repo / path
        require(not f.is_symlink() and f.is_file() and build.sha(f) == digest,
                "effective source mismatch: " + path)


def validate(repo):
    repo = repo.resolve(strict=True)
    projects, spec = inputs()
    require((repo / ".git").is_dir() and not (repo / ".git").is_symlink(),
            "Wave 1 needs a consolidated checkout, not legacy project caches")
    require(build.HERE == repo / CORE / "ci/rodin/full166", "recipe not from this workspace")
    require(not git(repo, "remote") and not os.path.lexists(repo / ".git/objects/info/alternates"),
            "distribution must be self-contained")
    marker = json.loads((repo / IDENTITY).read_bytes())
    require(marker["profile"] == NAME and marker["lock"] == build.sha(build.HERE / "source-lock.xml"),
            "wrong offline identity")
    require(git(repo, "rev-parse", "HEAD:" + CORE).decode().strip() == marker["kernel_tree"],
            "kernel tree mismatch")
    deps = [p["path"] for p in projects if p["path"] != CORE]
    require(set(deps) == set(spec["trees"]), "dependency set")
    actual = git(repo, "rev-parse", *("HEAD:" + d for d in deps)).decode().splitlines()
    require(actual == [spec["trees"][d] for d in deps], "dependency tree mismatch")
    for p in projects:
        require(not os.path.lexists(repo / p["path"] / ".git"), "nested git: " + p["path"])
        for src, dest in p["links"]:
            link = repo / dest
            require(link.is_symlink() and link.resolve(strict=True) ==
                    (repo / p["path"] / src).resolve(strict=True), "wrong link: " + dest)
    git(repo, "diff", "--quiet", "HEAD", "--")
    for entry in git(repo, "ls-files", "--others", "-z").split(b"\0"):
        if entry and entry.split(b"/", 1)[0] not in {
                b"bazel-bin", b"bazel-out", b"bazel-src", b"bazel-testlogs", b"out"}:
            raise ValueError("untracked source in consolidated workspace")
    source_check(repo, spec)
    return marker


def assemble(donors, dest):
    projects, spec = inputs()
    donors = donors.resolve(strict=True)
    dest = dest.absolute()
    require(not dest.exists() and not dest.is_symlink(), "never replace an existing bundle")
    require(not git(ROOT, "status", "--porcelain"), "commit the kernel and recipe first")
    # Re-export from the previous single checkout without any original donor.
    reuse = (donors / IDENTITY).is_file()
    objects = []
    trees = {}
    for p in projects:
        name = p["path"]
        d = ROOT if name == CORE else (donors if reuse else donors / name)
        require(d.resolve(strict=True) == d, "redirected donor")
        rev = "HEAD" if name == CORE else (spec["trees"][name] if reuse else p["rev"])
        require(git(d, "rev-parse", "--show-toplevel").decode().strip() == str(d), "missing donor")
        tree = git(d, "rev-parse", "--verify", rev + "^{tree}").decode().strip()
        trees[name] = tree
        obj = git(d, "rev-parse", "--path-format=absolute",
                  "--git-path", "objects").decode().strip()
        if obj not in objects:
            objects.append(obj)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".wave1-") as td:
        repo = Path(td)
        git(repo, "init", "-q", "--template=", "--object-format=sha1")

        def run(*args, data=None):
            return git(repo, *args, data=data, objects=objects).decode().strip()

        def add(path, content, mode="100644"):
            blob = run("hash-object", "-w", "--stdin", data=content)
            run("update-index", "--add", "--cacheinfo", mode, blob, path)

        for name, tree in trees.items():
            run("read-tree", "--prefix=" + name + "/", tree)
        for p in projects:
            for src, destlink in p["links"]:
                target = os.path.relpath(Path(p["path"]) / src, Path(destlink).parent)
                add(destlink, os.fsencode(target), "120000")
        for name in ([] if reuse else build.PATCHES):
            run("apply", "--cached", "--directory=" + build.KDM, str(build.HERE / "patches" / name))
        add(build.KDM + "/kernel/configs/rodin-arch.config",
            (build.HERE / "patches" / build.OVERLAY_COPY).read_bytes())
        marker = dict(profile=NAME, kernel_commit=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                      kernel_tree=trees[CORE], lock=build.sha(build.HERE / "source-lock.xml"))
        add(IDENTITY, (json.dumps(marker, sort_keys=True) + "\n").encode())
        root = run("write-tree")
        for name, expected in spec["trees"].items():
            actual = run("rev-parse", root + ":" + name)
            require(actual == expected, "wrong final tree: " + name + " " + actual)
        for name, expected in spec["effective_sha256"].items():
            raw = git(repo, "cat-file", "blob", root + ":" + name, objects=objects)
            require(hashlib.sha256(raw).hexdigest() == expected, "wrong source: " + name)
        require(not any(line.startswith("160000 ") for line in
                        run("ls-tree", "-r", root).splitlines()), "gitlink in distribution")
        commit = run("commit-tree", root, "-m", NAME + " private offline distribution")
        run("update-ref", "refs/heads/main", commit)
        tmp = repo / "wave1.bundle"
        run("bundle", "create", str(tmp), "refs/heads/main")
        os.chmod(tmp, 0o600)
        os.link(tmp, dest)
        print(json.dumps(dict(marker, commit=commit, tree=root, sha256=build.sha(dest),
                              size=dest.stat().st_size, hw=0), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("donors", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    assemble(args.donors, args.dest)
