"""R2 activation, requires separate owner approval. No migrations or booking writes."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import socket
import sys
import tempfile
import types
import urllib.request

BASE = "https://raw.githubusercontent.com/mahmood1990farhat-hub/act-website-automation/"
R1 = "c7e97e2504ddc3f03f3341a114aa69cc57d1f85c/ops/ovh_journey_20261229/"
R2 = "bff7162a6af228fcb6ae6b66b133fb4b34d04a9b/ops/ovh_booking_20270101/"
HELPERS = {
    "stage": (R2+"stage.py", "7b48043fadf2f3e7e659ce8c380464fc79d540a8fd4877cb8232edbe75ede2dd"),
    "activate": (R1+"activate.py", "c14b759e15719fb13456421b0feb870abe38203a95e4e998c74dce5b871762b8"),
    "release": (R1+"release.py", "8004e285ad312e9926ccc4118e951e3e9345da6b9c87dd16b81f5c7656a9d817"),
    "routes": (R1+"routes.py", "1aea4fee099ed1f8f54d93b11b2c14a20566fcde99ed1ce244938391a2b8f163"),
    "candidate_check": (R1+"candidate_check.py", "30c817ee0004a31fbcd725400b1299640741649b0bc61567c64fdb52be01caaa"),
}
UNITS = ("full-api", "full-confirm", "schedule", "dev-web")
ROOT = Path("/etc/systemd/system")
NAME = "zz-act-release2.conf"
phase = "inputs"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def mark(label):
    global phase
    phase = label
    print(label, flush=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def helpers(folder):
    loaded = {}
    for name, (relative, sha) in HELPERS.items():
        path = folder / (name + ".py")
        with urllib.request.urlopen(BASE + relative, timeout=45) as response:
            raw = response.read(2_000_000)
        require(digest(raw) == sha, "helper checksum " + name)
        path.write_bytes(raw)
        mod = types.ModuleType("act_r2_" + name)
        mod.__file__ = str(path)
        exec(compile(raw, str(path), "exec"), mod.__dict__)
        loaded[name] = mod
    return loaded


def paths(roots):
    return {u: str(roots["web" if u == "dev-web" else "backend"]) for u in UNITS}


def cache_directives(old, new, settings):
    before = old + "/.next/cache"
    entries = shlex.split(settings)
    require(entries.count(before) == 1, "previous cache path")
    require(all(re.fullmatch(r"[-+]?/[A-Za-z0-9_./-]+", x) for x in entries), "cache rules")
    require(not any(old in x and x != before for x in entries), "other website write path")
    entries[entries.index(before)] = new + "/.next/cache"
    return "ReadWritePaths=\nReadWritePaths=" + " ".join(entries) + "\n"


def configs(a, r, old, new):
    before, drafts = {}, {}
    for name in UNITS:
        unit = a.unit(name)
        p = lambda key: a.prop(unit, key)
        require(p("NeedDaemonReload") == "no" and p("WorkingDirectory") == old[name], "unit drift " + name)
        require(not p("EnvironmentFiles") and not p("UnsetEnvironment").strip(), "environment drift")
        for key in ("ExecStart", "ExecStartPre", "ExecStop", "ExecReload", "ExecStartPost",
                    "BindPaths", "BindReadOnlyPaths", "ReadOnlyPaths", "InaccessiblePaths"):
            require(old[name] not in p(key), "extra release reference " + name)
        files = [Path(p("FragmentPath"))] + [Path(x) for x in p("DropInPaths").split()]
        require(all(f.is_file() and f.resolve()==f for f in files), "configuration path")
        require(not any(f.name >= NAME for f in files[1:]), "override precedence")
        for root in (ROOT, Path("/run/systemd/system"), Path("/usr/lib/systemd/system")):
            require(not os.path.lexists(root / (unit + ".d") / NAME), "existing R2 override")
        before[name] = {str(f): digest(f.read_bytes()) for f in files}
        data = r.preview(name, old[name], new[name], p("Environment"))
        if name == "dev-web":
            require(p("ProtectSystem") == "strict", "website protection drift")
            data += cache_directives(old[name], new[name], p("ReadWritePaths"))
        else:
            require(old[name] not in p("ReadWritePaths"), "backend write path")
        drafts[name] = data.encode()
    return before, drafts


def put_overrides(drafts, root=ROOT):
    written = []
    try:
        for name, data in drafts.items():
            path = root / ("act-" + name + ".service.d") / NAME
            require(path.parent.is_dir() and path.resolve() == path, "override target")
            with path.open("xb") as f:
                written.append(path)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
    except BaseException:
        for path in reversed(written):
            path.unlink()
        raise


def remove_overrides(drafts, root=ROOT):
    targets = [(root / ("act-" + n + ".service.d") / NAME, data) for n, data in drafts.items()]
    for path, data in targets:
        require(path.is_file() and path.resolve()==path and path.read_bytes()==data, "rollback drift")
    for path, _ in targets:
        path.unlink()


def protect_tree(root, name):
    account = pwd.getpwnam(name)
    for p in [root, *root.rglob("*")]:
        if p.is_symlink():
            continue
        require(p.is_dir() or p.is_file(), "unexpected release file")
        os.chown(p, 0, account.pw_gid)
        p.chmod(0o750 if p.is_dir() or p.stat().st_mode & 0o111 else 0o640)
    if name == "act-web":
        cache = root / ".next/cache"
        cache.mkdir(mode=0o700)
        os.chown(cache, account.pw_uid, account.pw_gid)


def build(a, rel, stage, copy, probe, folder, newroots, olddata, overlay):
    liveweb = stage.ROOTS["web"]
    values = rel.public_config(liveweb, a.process_env("dev-web"))
    keys, used = rel.public_parity(liveweb, values)
    require(any(k.startswith(b"pk_test_") for k in keys) and any(k.startswith(b"AIza") for k in keys)
            and not any(k.startswith(b"pk_live_") for k in keys), "public credentials")
    jail = folder / "root"
    web = jail / "work/web"
    web.parent.mkdir(parents=True)
    modules = copy.dependency_root(liveweb, liveweb.parent)
    require(copy.copy_sources(liveweb, web, False, modules)==0, "website copy")
    backend = newroots["backend"]
    shutil.copytree(stage.ROOTS["backend"], backend, symlinks=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for key, value in overlay.items():
        area, name = key.split("/", 1)
        target = (backend if area == "backend" else web) / name
        require(target.resolve() == target and (not target.exists() or target.read_bytes()==olddata[key]), "overlay target")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(value)
    mark("BUILD_PUBLIC_CONFIGURATION")
    rel.build(jail, values, probe)
    require(rel.public_parity(web, values)==(keys, used), "public settings differ")
    output = newroots["web"]
    build_digest = rel.build_digest(web / ".next")
    shutil.copytree(web, output, symlinks=True, ignore=lambda d,n:
                    {"cache"} if Path(d)==web/".next" else set())
    a.check_local_modules(copy, output)
    require(rel.build_digest(output / ".next")==build_digest, "build copy")
    protect_tree(backend, "act")
    protect_tree(output, "act-web")
    for key, value in overlay.items():
        area, name = key.split("/", 1)
        require((newroots[area]/name).read_bytes()==value, "installed file drift")
    print("PUBLIC_BUILD_AND_RELEASE_FILES_VERIFIED", flush=True)
    return build_digest


def switch(a, stage, r, old, new, drafts, ids):
    changed = False
    try:
        mark("DRAIN")
        a.stop()
        mark("SWITCH")
        put_overrides(drafts)
        changed = True
        a.ctl("daemon-reload")
        mark("VERIFY")
        a.start(new, r, ids)
        a.verify_paths(new)
        print("R2_ACTIVATED_HEALTHY", flush=True)
    except BaseException:
        mark("RECOVERY")
        if changed:
            a.stop()
            remove_overrides(drafts)
            a.ctl("daemon-reload")
        a.start(old, r)
        a.verify_paths(old)
        print("R1_RESTORED_HEALTHY", flush=True)
        raise


def main():
    require(sys.argv[1:] == ["--activate"] and os.getuid()==0 and
            socket.gethostname()=="vps-746cb6a8", "explicit activation mode and OVH host required")
    os.umask(0o077)
    with open("/run/act-r1-deploy.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(prefix="act-r2-release-",dir="/var/tmp") as temp:
            folder=Path(temp)
            h=helpers(folder)
            a, rel, r, stage = (h[x] for x in ("activate","release","routes","stage"))
            a.rel=rel
            rel.OLD=stage.ROOTS
            copy=types.ModuleType("copy_helpers")
            exec(compile(stage.fetch(stage.HELPER,stage.HELPER_HASH),"copy_helpers","exec"),copy.__dict__)
            stage.check_services()
            require(shutil.disk_usage("/srv/act").free > 12*1024**3,"space")
            original=stage.baseline(stage.ROOTS)
            overlay,_=stage.assemble(original,stage.remote)
            require(len(overlay)==15, "overlay size")
            old=paths(stage.ROOTS)
            require(a.active(a.TIMER) and a.health(old,r) and a.origin_ready(r),"previous health")
            startup=a.prop(a.unit("full-api"),"ExecStartPre")
            hook=re.search(r"\s(/[A-Za-z0-9_./-]+\.py)(?:\s|$)",startup)
            require(hook and digest(Path(hook[1]).resolve().read_bytes())==
                    "f78ce978bb97783660ce3d3a3fdec870ed5c640e9a5fd0f0b654ace1a2625f70","startup drift")
            a.verify_paths(old)
            ids=a.django_read(a.process_env("full-api"),old,True)
            # A new, uniquely named parent is retained if preparation fails.
            token=folder.name.rsplit("-",1)[1]
            newroots={k:p.with_name(("build-fare-r2-" if k=="web" else "fare-r2-")+token)
                      for k,p in stage.ROOTS.items()}
            require(all(not os.path.lexists(p) for p in newroots.values()),"release path")
            new=paths(newroots)
            before,drafts=configs(a,r,old,new)
            mark("PREPARE_VERSIONED_RELEASE")
            build_id=build(a,rel,stage,copy,folder/"candidate_check.py",folder,newroots,original,overlay)
            a.WEB_ROOT=newroots["web"]
            a.CACHE=a.WEB_ROOT/".next/cache"
            a.CACHE_RULE="ReadWritePaths="+str(a.CACHE)
            a.test_access()
            require(a.read_installed_schema(a.process_env("full-api"),new)==ids,"candidate database identity")
            mark("BACKUP")
            a.backup()
            mark("FINAL_GUARDS")
            require(stage.baseline(stage.ROOTS)==original and configs(a,r,old,new)==(before,drafts),"baseline drift")
            require(a.health(old,r) and a.origin_ready(r) and a.active(a.TIMER),"current service health")
            require(a.django_read(a.process_env("full-api"),old,True)==ids,"database identity")
            recovery=Path(tempfile.mkdtemp(prefix="act-r2-recovery-",dir="/root"))
            for k,data in drafts.items():
                (recovery/(k+".proposed")).write_bytes(data)
            (recovery/"record.json").write_text(json.dumps(dict(previous=old,candidate=new,original=before,
                  build=build_id,overrides={k:digest(v) for k,v in drafts.items()}),indent=2))
            print("RECOVERY_DIRECTORY",recovery,flush=True)
            switch(a,stage,r,old,new,drafts,ids)


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        print("STOP",phase,type(exc).__name__,str(exc) if type(exc)==RuntimeError else "",flush=True)
        sys.exit(1)
