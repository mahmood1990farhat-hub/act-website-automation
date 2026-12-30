"""Read V4 web exit evidence and probe the installed release in a private network."""
import json, os, re, shutil, socket, stat, subprocess, sys, tempfile
from pathlib import Path

W=Path('/srv/act/website/build-journey-4d0c0b7-174b8eed')
OLD=Path('/srv/act/website/build-20261225-4c69a03')
NODE=Path('/srv/act/website/runtimes/recovery-node24-45c1dfa1aa48/node')
UNIT='act-dev-web.service'
LOG=Path('/root/act-r1-activation.RM313rvj/activation.log')
ROLL=Path('/root/act-r1-recovery-8scg_0bd/rollback')
def check(ok,why):
    if not ok: raise SystemExit('STOP '+why)
def call(args):
    return subprocess.run(args,cwd='/',env={'PATH':'/usr/bin:/bin','LC_ALL':'C'},capture_output=True,timeout=30,check=True).stdout.decode(errors='replace')
def prop(k):
    return call(['/usr/bin/systemctl','show',UNIT,'-p',k,'--value']).strip()
def classify(text):
    tokens=('EACCES','EPERM','EROFS','ENOENT','EADDRINUSE','MODULE_NOT_FOUND','ERR_REQUIRE_ESM','ENOTDIR',
            'cannot find module','permission denied','read-only file system','failed to load','out of memory',
            'failed to start','no such file','production build','next.config','typescript','node_modules',
            '.next/','BUILD_ID','/work/web','/srv/act/website','/run/','/tmp/','unix socket','listen ',
            'syntaxerror','typeerror','referenceerror','invalid','missing','unknown option','unsupported',
            'server.js','sharp','turbopack','cache','manifest','npm','next start','ready in','uncaught',
            'standalone','webpack','required-server-files','cannot find package','ERR_MODULE_NOT_FOUND')
    return [t for t in tokens if t.lower() in text.lower()]
def events(msg):
    vals=re.findall(r'\b(?:status=\d{1,3}|code=(?:exited|killed|dumped)|exit-code|start-limit-hit|oom-kill|signal|timeout|CHDIR|EXEC|NAMESPACE|SEGV|KILL|TERM|ABRT|failed with result|[Ss]tarted|[Ss]topped|[Ss]topping|[Ss]tarting|[Ss]cheduled restart)\b',msg)
    return vals
def inspect():
    start=int(ROLL.stat().st_mtime)-2
    end=int(LOG.stat().st_mtime)+2
    check(0<end-start<3600,'interval')
    lines=call(['/usr/bin/journalctl','--no-pager','-o','json','--since=@'+str(start),'--until=@'+str(end),'-u',UNIT,'-n','1000'])
    for line in lines.splitlines():
        row=json.loads(line)
        msg=row.get('MESSAGE')
        if not isinstance(msg,str): continue
        tags=events(msg) if row.get('_PID')=='1' else []
        if tags: print('V4_SECOND',int(row['__REALTIME_TIMESTAMP'])//1000000-start,tags)
    check(prop('WorkingDirectory')==str(OLD) and prop('User')=='act-web','service drift')
    pid=int(prop('MainPID'))
    check(pid>1 and Path('/proc',str(pid),'cwd').resolve()==OLD,'live path')
    for key in ('StandardOutput','StandardError','Restart','ProtectSystem'):
        v=prop(key)
        print(key,v if v in ('journal','inherit','null','file','append','truncate','always','on-failure','yes','no','strict','full','on-abnormal') else 'other')
    for fd in ('1','2'):
        file=Path('/proc',str(pid),'fd',fd)
        try:
            st=file.stat()
            if not stat.S_ISREG(st.st_mode): continue
            target=os.readlink(file)
            if not target.startswith(('/var/log/','/run/act-','/srv/act/website/')): continue
            with file.open('rb') as f:
                f.seek(max(0,st.st_size-262144))
                print('LOG_TAIL_HINTS',fd,classify(f.read().decode(errors='replace')))
        except OSError: print('LOG_UNAVAILABLE',fd)
    script=prop('ExecStart')
    print('LAUNCH_MARKERS',[v for v in ('node_modules','/node ','/bin/sh','/bin/bash','-c ','next start','dist/bin/next','/usr/bin/env','/run/','/etc/','/usr/local/','server.js','/work/web','-p ','-H ','--port','--hostname','umask','test ','cd ') if v in script])
    print('RUNTIME_NODE_MATCH',Path('/proc',str(pid),'exe').resolve()==NODE)
    print('SERVICE_PATH_RULES',[k for k in ('ReadOnlyPaths','ReadWritePaths','BindPaths','BindReadOnlyPaths','ExecPaths','NoExecPaths','InaccessiblePaths','RootDirectory','TemporaryFileSystem') if prop(k)])
    for key in ('ExecStart','Environment','BindPaths','BindReadOnlyPaths','ReadWritePaths'):
        v=prop(key)
        print(key,'OLD_LITERAL',str(OLD) in v,'BUILD_PATTERN','build-' in v)
    for folder in (OLD,W):
        print('LIVE' if folder==OLD else 'R1','ROOT_MODE',oct(stat.S_IMODE(folder.stat().st_mode)),
              'DOTENV_COUNT',len(list(folder.glob('.env*'))),
              'OUTPUTS',{f:(folder/f).exists() for f in ('.next/standalone','server.js','.next/required-server-files.json','.next/BUILD_ID')})
    print('ROOT_ENTRIES_DIFFER',len(set(p.name for p in OLD.iterdir())^set(p.name for p in W.iterdir())))
    print('LINKS_OUTSIDE',sum(p.is_symlink() and not p.resolve().is_relative_to(W) for p in W.rglob('*')))
INSIDE=r"""
import os, sys, socket, time, subprocess, http.client, re
from pathlib import Path
root=Path.cwd()
assert os.getuid()!=0 and os.readlink('/proc/self/ns/net')!=sys.argv[1]
assert os.statvfs(root).f_flag & os.ST_RDONLY
assert [s.split(':')[0].strip() for s in Path('/proc/self/net/dev').read_text().splitlines()[2:]]==['lo']
print('ISOLATED',flush=True)
port=31791
env=dict(PATH='/usr/bin:/bin',HOME='/tmp',NODE_ENV='production',NEXT_TELEMETRY_DISABLED='1')
p=subprocess.Popen([sys.argv[2],'node_modules/next/dist/bin/next','start','-H','127.0.0.1','-p',str(port)],env=env,stdout=sys.stderr)
def get(path):
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
    try:
        c.request('GET',path)
        r=c.getresponse()
        return r.status,r.read(4000000)
    finally:c.close()
try:
    for i in range(100):
        if p.poll() is not None:
            print('EXIT',p.returncode,flush=True)
            sys.exit(2)
        try:
            with socket.create_connection(('127.0.0.1',port),timeout=1): break
        except OSError: time.sleep(.25)
    else: sys.exit(3)
    for lang in ('en','ar'):
        code,body=get('/'+lang)
        print(lang,code,flush=True)
        match=re.search(rb'["\x27](/_next/static/[\w./-]+\.(?:css|js))["\x27?]',body)
        if not match or b'..' in match[1] or code!=200 or b'NEXT_HTTP_ERROR_FALLBACK' in body: sys.exit(4)
        status,data=get(match[1].decode())
        print('asset',status,flush=True)
        if status!=200 or not data: sys.exit(5)
finally:
    if p.poll() is None:
        p.terminate()
        try: p.wait(6)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
"""
def probe():
    check(W.resolve()==W and W.stat().st_uid==0 and NODE.resolve()==NODE,'candidate')
    with tempfile.TemporaryDirectory(prefix='act-web-check-',dir='/var/tmp') as td:
        jail=Path(td)
        for name in ('tmp','run','etc','usr','dev','proc','sys',str(W)[1:],str(NODE.parent)[1:]):
            (jail/name).mkdir(parents=True,exist_ok=True)
        for f in jail.rglob('*'): f.chmod(0o755)
        (jail/'tmp').chmod(0o1777)
        for name in ('bin','sbin','lib','lib64'): (jail/name).symlink_to('usr/'+name)
        for name in ('ld.so.cache','hosts','nsswitch.conf'):
            shutil.copyfile('/etc/'+name,jail/'etc'/name)
            (jail/'etc'/name).chmod(0o644)
        (jail/str(NODE)[1:]).touch()
        jail.chmod(0o755)
        props=['RootDirectory='+td,'User=act-web','Group=act-web','PrivateNetwork=yes','PrivateDevices=yes',
               'MountAPIVFS=yes','ProtectProc=invisible','NoNewPrivileges=yes','CapabilityBoundingSet=',
               'RestrictNamespaces=yes','RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK',
               'WorkingDirectory='+str(W),'MemoryMax=2G','CPUQuota=150%','TasksMax=200','RuntimeMaxSec=90',
               'LimitCORE=0','UMask=0077','Nice=15','BindReadOnlyPaths=/usr '+str(W)+' '+str(NODE)]
        r=subprocess.run(['/usr/bin/systemd-run','--wait','--pipe','--collect','--quiet']+
             ['--property='+v for v in props]+['/usr/bin/env','-i','/usr/bin/python3','-IB','-c',INSIDE,
             os.readlink('/proc/self/ns/net'),str(NODE)],capture_output=True,timeout=120)
        print('PRIVATE_PROBE_STATUS',r.returncode)
        for line in r.stdout.decode(errors='replace').splitlines():
            if re.fullmatch(r'ISOLATED|(?:en|ar|asset|EXIT) -?\d{1,3}',line): print(line)
        print('PRIVATE_STARTUP_HINTS',classify(r.stderr.decode(errors='replace')))
        return probe_passed(r)
def probe_passed(r):
    return r.returncode==0 and r.stdout.splitlines()==[
        b'ISOLATED',b'en 200',b'asset 200',b'ar 200',b'asset 200']
def main():
    check(os.getuid()==0 and socket.gethostname()=='vps-746cb6a8','host')
    check(all(x in LOG.read_bytes() for x in (b'0010_COMMITTED',b'INTERRUPTED_AT VERIFY_SERVICES',b'PREVIOUS_SERVICE_PATHS_RESTORED')),'state')
    inspect()
    probe()
    print('WEB_EXIT_CHECK_COMPLETE')
if __name__=='__main__':
    try: main()
    except Exception as exc: sys.exit('STOP '+type(exc).__name__)
