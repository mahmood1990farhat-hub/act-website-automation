"""V5: inspect the effective web launcher and compare two isolated launches."""
import socket
import sys,os,subprocess,json,stat,hashlib,re,tempfile,shutil
from pathlib import Path
UNIT='act-dev-web.service'
OLD=Path('/srv/act/website/build-20261225-4c69a03')
NEW=Path('/srv/act/website/build-journey-4d0c0b7-174b8eed')
NODE=Path('/srv/act/website/runtimes/recovery-node24-45c1dfa1aa48/node')
def check(ok,msg):
    if not ok: raise SystemExit('STOP '+msg)
def call(*cmd):
    return subprocess.run(cmd,check=True,timeout=15,cwd='/',capture_output=True,
                          env={'PATH':'/usr/bin:/bin','LC_ALL':'C'}).stdout.decode(errors='replace').strip()
def prop(k):
    return call('/usr/bin/systemctl','show',UNIT,'-p',k,'--value')
def command():
    try:
        bus='org.freedesktop.systemd1'
        path='/org/freedesktop/systemd1/unit/act_2ddev_2dweb_2eservice'
        data=json.loads(call('/usr/bin/busctl','--system','--json=short','get-property',bus,path,bus+'.Service','ExecStart'))['data']
        if len(data)==1 and data[0][0]==data[0][1][0]: return data[0][1]
    except Exception: pass
    m=re.search(r'argv\[\]=(.*?) ;',prop('ExecStart'))
    if m and re.fullmatch(r'[/a-zA-Z0-9_.-]+',m[1]): return [m[1]]
    return []
def labels(s):
    rules={'old':str(OLD),'new':str(NEW),'build':'build-','dependencies':'node_modules',
     'next_cli':'dist/bin/next','type_config':'next.config','standalone':'standalone',
     'compiled':'.next','build_id':'BUILD_ID','manifest':'manifest','cache':'cache',
     'cwd':'cwd','pwd':'pwd','chdir':'chdir','cd':'cd ','path_check':'realpath',
     'symlink':'readlink','mode':'chmod','owner':'chown','permission':'stat(',
     'hash':'sha256','node':'node','socket':'sock','listen':'listen','bind':'bind',
     'port':'port','loopback':'127.0.0.1','runtime':'/run/','website':'/srv/act/website',
     'config':'/etc/','temp':'/tmp/','check':'test ','exit':'exit','exec':'exec','guard':'assert',
     'shell':'/sh','bash':'bash','python':'python','import':'require(','dotenv':'.env',
     'loader':'source ','redirect':'/dev/null','production':'production','error':'throw ',
     'umask':'umask','workdir':'workingdirectory','env':'environ','preload':'--require'}
    rules.update({'link_test':'-L ','dir_test':'-d ','file_test':'-f ','executable_test':'-x ',
        'islink':'islink','is_symlink':'is_symlink','resolve':'resolve','relative':'relative',
        'mode_550':'550','mode_750':'750','group':'gid','uid':'uid','version':'version',
        'old_name':'4c69a03','hash_tool':'sha256sum','permissions':'perms','shared':'shared/',
        'test_equal':'==','not_equal':'!=','disjunction':'||','return':'return ','shell_fail':'set -',
        'symlink_api':'symlink','build_output':'required-server-files','strict':'strict','cli_start':'start',
        'directory':'is_dir','directory_api':'isdir','external_path':'/opt/','real_path':'realpath',
        'service':'systemd','script_import':'import ','raise':'raise ','node_opts':'NODE_OPTIONS'})
    return [k for k,v in rules.items() if v.lower() in s.lower()]
def errors(s):
    tokens=['ENOENT','EPERM','EACCES','EROFS','EADDRINUSE','EADDRNOTAVAIL','MODULE_NOT_FOUND',
        'cannot find module','permission denied','not found','read-only file system','invalid',
        'failed to load','no such file','syntaxerror','typeerror','referenceerror','error:',
        'unsupported','missing','cannot find package','operation not permitted','is a directory',
        'not a directory','address already in use','ready in','failed to start','traceback',
        'runtimeerror','assertionerror','unexpected','mismatch','bad option','unknown option']
    return [x for x in tokens if x.lower() in s.lower()]
def script(path):
    if not re.fullmatch(r'/(?:etc/act[^/]*|run/act[^/]*|usr/local|opt/act[^/]*|srv/act)/[A-Za-z0-9_./-]+',path): return None
    p=Path(path)
    if not p.is_file() or p.resolve()!=p: return None
    st=p.stat()
    if st.st_uid!=0 or st.st_mode&0o022 or st.st_size>256000: return None
    b=p.read_bytes()
    if b'\0' in b: return None
    return b
def summary(argv):
    print('ARG_COUNT',len(argv),'ARGS',[labels(arg) for arg in argv[:10]])
    sources={}
    for arg in argv[:3]:
        b=script(arg)
        if not b: continue
        sources[arg]=b
        lines=b.decode(errors='replace').splitlines()
        print('CUSTOM_LAUNCHER',len(lines),'SHA256',hashlib.sha256(b).hexdigest())
        for i,line in enumerate(lines[:120],1):
            tags=labels(line)
            if tags and not line.lstrip().startswith('# '):
                print('LINE',i,tags)
    return sources
def mounts(pid):
    base=Path('/proc',str(pid),'root')
    for name,root in [('baseline',OLD),('candidate',NEW)]:
        print('VISIBLE',name,end=' ')
        for rel in ('.','node_modules','node_modules/next/dist/bin/next','.next/BUILD_ID','.next/server','.next/cache','next.config.ts'):
            p=root/rel
            try:
                st=p.stat()
                other=(base/str(p)[1:]).stat()
                value='same' if os.path.samestat(st,other) else 'remapped'
            except OSError: value='unavailable'
            print(rel,value,end=' ')
        print()
    for k in ('BindPaths','BindReadOnlyPaths','ReadWritePaths','InaccessiblePaths','NoExecPaths','TemporaryFileSystem'):
        v=prop(k)
        if not v: continue
        print(k,labels(v),'covers',[(tag,any(path.is_relative_to(part.strip('-+')) for part in re.split('[ :]',v) if part.strip('-+').startswith('/'))) for tag,path in [('old',OLD),('new',NEW),('node',NODE)]])
    for k in ('PrivateNetwork','DynamicUser','PrivateTmp','NoNewPrivileges'):
        print(k,prop(k)=='yes')
    print('SYSTEMD_CREDENTIALS',bool(prop('LoadCredential') or prop('SetCredential')))
    for f in ('package.json','next.config.ts','.next/required-server-files.json','.next/BUILD_ID'):
        a,b=OLD/f,NEW/f
        print('PAIR',f,'same_bytes',a.read_bytes()==b.read_bytes(),'modes',oct(a.stat().st_mode&511),oct(b.stat().st_mode&511))
    for p in [OLD,NEW]:
        obj=json.loads((p/'.next/required-server-files.json').read_bytes())
        print('BUILD',('old' if p==OLD else 'new'),'appdir_matches',obj.get('appDir')==str(p),
              'required_missing',sum(not (p/f).is_file() for f in obj.get('files',[]) if not f.startswith('/') and '..' not in Path(f).parts))
INSIDE=r"""
import sys,os,subprocess,json,time,socket
from pathlib import Path
assert os.getuid()!=0 and os.readlink('/proc/self/ns/net')!=sys.argv[1]
assert os.statvfs('.').f_flag & os.ST_RDONLY
assert [s.split(':')[0].strip() for s in Path('/proc/self/net/dev').read_text().splitlines()[2:]]==['lo']
args,env=json.load(sys.stdin)
print('ISOLATED',flush=True)
p=subprocess.Popen(args,env=env,stdin=subprocess.DEVNULL,stdout=sys.stderr)
try:
    for i in range(100):
        if p.poll()!=None:
            print('EXIT',p.returncode,flush=True)
            break
        if i%4==3:
            socks={row.split()[9] for t in ('tcp','tcp6') if Path('/proc/net',t).exists() for row in Path('/proc/net',t).read_text().splitlines()[1:] if row.split()[3]=='0A'}
            socks.update(row.split()[6] for row in Path('/proc/net/unix').read_text().splitlines()[1:] if row.split()[3]=='00010000')
            for fd in Path('/proc',str(p.pid),'fd').glob('*'):
                try: target=os.readlink(fd)
                except OSError: continue
                if target.startswith('socket:[') and target[8:-1] in socks:
                    print('LISTENING',flush=True)
                    sys.exit(0)
        time.sleep(.12)
    else: print('NO_LISTENER',flush=True)
finally:
    if p.poll()==None:
        p.terminate()
        try:p.wait(5)
        except subprocess.TimeoutExpired:p.kill();p.wait()
"""
def private(root,argv,sources,env,dirs):
    import pwd
    user=pwd.getpwnam('act-web')
    with tempfile.TemporaryDirectory(dir='/var/tmp',prefix='act-launch-') as tmp:
        jail=Path(tmp)
        def folder(p):
            dest=jail/str(p).lstrip('/')
            dest.mkdir(parents=True,exist_ok=True)
            return dest
        deps=(root/'node_modules').resolve(strict=True)
        check(deps.is_relative_to(OLD.parent) and deps!=OLD.parent and not root.is_relative_to(deps),'dependency location')
        mounts=['/usr',str(NODE),str(root)]
        if not deps.is_relative_to(root): mounts.append(str(deps))
        for path in mounts: check(re.fullmatch(r'/[a-zA-Z0-9_./-]+',path) and Path(path).resolve()==Path(path),'mount path')
        for name in ('tmp','run','etc','dev','proc','sys','usr',root,NODE.parent,deps):folder(name)
        for name in dirs:folder(name)
        for name in sources:folder(Path(name).parent)
        for f in jail.rglob('*'): f.chmod(0o755)
        for name,b in sources.items():
            f=jail/name[1:]
            f.write_bytes(b)
            os.chown(f,0,user.pw_gid)
            f.chmod(0o750)
        (jail/'tmp').chmod(0o1777)
        for name in ('bin','sbin','lib','lib64'): (jail/name).symlink_to('usr/'+name)
        for name in ('ld.so.cache','hosts','nsswitch.conf'):
            shutil.copyfile('/etc/'+name,jail/'etc'/name)
            (jail/'etc'/name).chmod(0o644)
        (jail/str(NODE)[1:]).touch()
        for name in dirs:
            d=folder(name)
            os.chown(d,user.pw_uid,user.pw_gid)
        os.chown(jail,0,user.pw_gid)
        jail.chmod(0o750)
        props=['RootDirectory='+tmp,'User=act-web','Group=act-web','PrivateNetwork=yes','PrivateDevices=yes',
               'MountAPIVFS=yes','ProtectProc=invisible','NoNewPrivileges=yes','CapabilityBoundingSet=',
               'RestrictNamespaces=yes','RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK',
               'WorkingDirectory='+str(root),'MemoryMax=2G','CPUQuota=150%','TasksMax=200','RuntimeMaxSec=40',
               'LimitCORE=0','UMask=0077','Nice=15','BindReadOnlyPaths='+' '.join(mounts)]
        r=subprocess.run(['/usr/bin/systemd-run','--wait','--pipe','--collect','--quiet']+
            ['--property='+v for v in props]+['/usr/bin/env','-i','/usr/bin/python3','-IB','-c',INSIDE,
            os.readlink('/proc/self/ns/net')],input=json.dumps([argv,env]).encode(),capture_output=True,timeout=60)
        print('LAUNCH',('old' if root==OLD else 'new'),'SANDBOX_STATUS',r.returncode)
        for line in r.stdout.decode(errors='replace').splitlines():
            if re.fullmatch(r'ISOLATED|LISTENING|NO_LISTENER|EXIT -?\d{1,3}',line): print(line)
        for i,line in enumerate(r.stderr.decode(errors='replace').splitlines()[:25],1):
            if errors(line) or labels(line):print('HINT',i,errors(line),labels(line))
def main():
    check(socket.gethostname()=='vps-746cb6a8' and os.getuid()==0,'host')
    check(prop('WorkingDirectory')==str(OLD) and prop('User')=='act-web','baseline')
    pid=int(prop('MainPID'))
    check(pid>1 and Path('/proc',str(pid),'cwd').resolve()==OLD and Path('/proc',str(pid),'exe').resolve()==NODE,'process')
    check(NEW.resolve()==NEW and NEW.stat().st_uid==0 and not (NEW/'node_modules').is_symlink(),'candidate')
    argv=command()
    sources=summary(argv)
    print('EXEC_CONFIG',labels(prop('ExecStart')))
    print('LIVE_ENV_MARKERS',labels(prop('Environment')))
    print('PROCESS_ARGS',labels(Path('/proc',str(pid),'cmdline').read_bytes().decode(errors='replace')))
    mounts(pid)
    if not argv or (argv[0] not in sources and argv[0] not in (str(NODE),'/usr/bin/env','/bin/sh','/bin/bash','/usr/bin/python3')):
        print('STATIC_ONLY_UNSUPPORTED_COMMAND')
        return
    if any('$' in arg or '%' in arg for arg in argv):
        print('STATIC_ONLY_EXPANSION')
        return
    env=dict(PATH='/usr/bin:/bin',HOME='/tmp',NODE_ENV='production',NEXT_TELEMETRY_DISABLED='1')
    dirs=set()
    for item in Path('/proc',str(pid),'environ').read_bytes().split(bytes(1)):
        key,_,val=item.decode(errors='replace').partition('=')
        if key in ('PATH','LANG','PORT','HOST','HOSTNAME','NODE_ENV','TZ','NEXT_TELEMETRY_DISABLED') and re.fullmatch(r'[A-Za-z0-9_./:-]{1,500}',val):env[key]=val
        if key in ('RUNTIME_DIRECTORY','TMPDIR') and re.fullmatch(r'/run/act[-_A-Za-z0-9/]+',val):dirs.add(val);env[key]=val
    for line in Path('/proc/net/unix').read_text().splitlines():
        cols=line.split()
        if len(cols)==8 and re.fullmatch(r'/run/act[-_A-Za-z0-9/]+/[A-Za-z0-9_.-]+',cols[7]):
            dirs.add(str(Path(cols[7]).parent))
    for raw in [prop('BindPaths'),prop('RuntimeDirectory')]+[v.decode(errors='replace') for v in sources.values()]:
        for d in re.findall(r'/run/act[A-Za-z0-9_-]+',raw): dirs.add(d)
    for root in (OLD,NEW):private(root,argv,sources,dict(env,PWD=str(root)),dirs)
    print('COMPARISON_FINISHED_NO_SWITCH')
if __name__=='__main__':
    try:main()
    except Exception as exc:
        import traceback
        frames=[f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__]
        sys.exit('STOP '+type(exc).__name__+' script_lines '+str(frames))
