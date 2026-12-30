"""Prepare review files only. No service, release, database or network operations."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tarfile
import tempfile

ARCHIVE='174b8eed31b1fc72a31ea7d3fce90f25a5c97c820b3e91ffcc75ff7898f914e4'
MANIFEST='2fbc7c3f6063fefe9c26f22962299ce8f42a376666ce85e03b8b6dcd0680efae'
ROUTES='1aea4fee099ed1f8f54d93b11b2c14a20566fcde99ed1ce244938391a2b8f163'
UNITS=('full-api','full-confirm','schedule','dev-web')
NAME='zz-act-journey.conf'
phase='inputs'


def check(ok, message):
    if not ok:
        raise SystemExit('STOP '+message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def regular(path, size=4000000):
    check(path.resolve(strict=True)==path and path.is_file() and path.stat().st_size<=size,
          'unexpected input type')
    return path.read_bytes()


def validated(review, roots):
    raw=regular(review/'journey.tar')
    manifest=regular(review/'files.json')
    check(sha(raw)==ARCHIVE and sha(manifest)==MANIFEST,'archive or manifest drift')
    entries=json.loads(manifest)
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as archive:
        check(archive.getnames()==sorted(entries) and len(entries)==14,'unexpected selection')
        for name,(old,new) in entries.items():
            area,rel=name.split('/',1)
            src=roots[area]/rel
            check(src.resolve(strict=False)==src,'source link')
            if old is None:
                check(not os.path.lexists(src),'new path occupied')
            else:
                check(sha(regular(src))==old,'baseline drift')
            check(archive.getmember(name).isfile() and sha(archive.extractfile(name).read())==new,
                  'candidate mismatch')
    return raw,manifest


def snapshot(unit,old,new,show,preview):
    def prop(k):
        return show(unit,k)
    check(prop('WorkingDirectory')==old and prop('NeedDaemonReload')=='no','unit changed '+unit)
    check(not prop('EnvironmentFiles') and not prop('UnsetEnvironment').strip(), 'environment review '+unit)
    check(not any(old in prop(k) for k in ('ExecStart','ExecStartPre','ExecStop','ExecReload',
          'ExecStartPost','ReadWritePaths','ReadOnlyPaths','BindPaths','BindReadOnlyPaths')),
          'additional path reference '+unit)
    paths=[Path(prop('FragmentPath'))]+[Path(x) for x in prop('DropInPaths').split()]
    check(not any(p.name==NAME for p in paths),'override exists')
    for parent in ('/etc/systemd/system','/run/systemd/system','/usr/lib/systemd/system'):
        check(not os.path.lexists(Path(parent)/('act-'+unit+'.service.d')/NAME),'override conflict')
    original={str(p):sha(regular(p)) for p in paths}
    env=prop('Environment')
    draft=preview(unit,old,new,env)
    before=preview(unit,old,old,env)
    check(draft.replace(new,old)==before and old not in draft,'round trip '+unit)
    check(draft.count(new)==(1 if unit=='dev-web' else 2),'override count')
    pre=prop('ExecStartPre')
    markers=[k for k in ('migrate','collectstatic','makemigrations','manage.py','django.setup',
                         'firebase','mkdir','unlink','chmod','chown','--check',' -c ') if k in pre.lower()]
    print('DRAFT',unit,'startup_review',bool(pre),'markers',markers,flush=True)
    return draft,before,{'source_hashes':original,'state':prop('ActiveState'),
                         'working_directory':old,'proposed':new,'startup_review':bool(pre),
                         'remove_only_if_matching':sha(draft.encode())}


def verify(directory, snippets):
    # Minimal synthetic units, never read live ExecStart or run a service.
    directory.mkdir()
    args=['/usr/bin/systemd-analyze','verify','--man=no','--generators=no']
    for unit,data in snippets.items():
        target=directory/('review-'+unit+'.service')
        target.write_text(data+'ExecStart=/usr/bin/true\n')
        args.append(str(target))
    result=subprocess.run(args,env={'PATH':'/usr/bin:/bin','LC_ALL':'C'},
                          capture_output=True,timeout=40)
    check(result.returncode==0 and not result.stderr.strip(),'synthetic systemd verification inconclusive')


def main(host,folder):
    global phase
    os.umask(0o077)
    check(socket.gethostname()==host and os.getuid()==0,'host or user')
    review=Path(folder)
    check(re.fullmatch('/var/tmp/act-review-[a-z0-9_]{8}',folder) and review.resolve(strict=True)==review
          and review.is_dir() and review.stat().st_uid==0 and review.stat().st_mode & 0o077==0,'review folder')
    helper=regular(Path(__file__).with_name('routes.py'))
    check(sha(helper)==ROUTES,'helper hash')
    ns={'__name__':'review_helpers'}
    exec(compile(helper,'routes.py','exec'),ns)
    show=ns['show']
    roots={'backend':Path(show('full-api','WorkingDirectory')),'web':Path(show('dev-web','WorkingDirectory'))}
    check(str(roots['backend'])=='/srv/act/backend/releases/20261215-c1638d3' and
          str(roots['web'])=='/srv/act/website/build-20261225-4c69a03','release changed')
    targets={'backend':roots['backend'].with_name('journey-b08ad81-'+ARCHIVE[:8]),
             'web':roots['web'].with_name('build-journey-4d0c0b7-'+ARCHIVE[:8])}
    check(not any(os.path.lexists(x) for x in targets.values()),'destination exists')
    phase='source comparison'
    raw,manifest=validated(review,roots)
    print('PINNED_OVERLAY_AND_BASELINES_VERIFIED',flush=True)
    drafts={}
    originals={}
    record={}
    for unit in UNITS:
        phase=unit
        area='web' if unit=='dev-web' else 'backend'
        drafts[unit],originals[unit],record[unit]=snapshot(
            unit,str(roots[area]),str(targets[area]),show,ns['preview'])
    phase='private review files'
    out=Path(tempfile.mkdtemp(prefix='act-switch-review-',dir='/var/tmp'))
    print('PRIVATE_BUNDLE',out,flush=True)
    (out/'journey.tar').write_bytes(raw)
    (out/'files.json').write_bytes(manifest)
    (out/'rollback.json').write_text(json.dumps(record,indent=2))
    (out/'RECOVERY.txt').write_text(
        'Review only. Never install the synthetic units or reference files. No candidate build is included.\n'
        'Only after separate live approval, isolate affected traffic and pause delivery. Compare original '
        'configuration hashes and introduced override hashes. Stop on drift. Remove only the matching new '
        'overrides from the approved switch. Reload service definitions and restore recorded paths and states. '
        'Preserve trips.0010 and new bookings. Keep driver access isolated if the old release exposes fares.\n')
    for unit in UNITS:
        (out/('act-'+unit+'.proposed')).write_text(drafts[unit])
        (out/('act-'+unit+'.before')).write_text(originals[unit])
    phase='syntax review'
    verify(out/'synthetic',drafts)
    verify(out/'synthetic-before',originals)
    sums=''.join(sha(p.read_bytes())+'  '+str(p.relative_to(out))+'\n'
                 for p in sorted(out.rglob('*')) if p.is_file())
    (out/'SHA256SUMS').write_text(sums)
    print('SYNTAX_AND_PATH_ROUNDTRIP_OK units=4')
    print('BUNDLE_INDEX_SHA256',sha(sums.encode()))
    print('REVIEW_ONLY_NO_ACTIVATION')


if __name__=='__main__':
    try:
        main(*sys.argv[1:])
    except Exception as exc:
        sys.exit('STOP '+phase+' '+type(exc).__name__)
