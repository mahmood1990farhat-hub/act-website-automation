"""Read only V5 launcher structure and release metadata. No credential reads."""
import json,ast,hashlib,io,os,pwd,re,socket,stat,subprocess,sys,tokenize
from pathlib import Path
OLD=Path('/srv/act/website/build-20261225-4c69a03')
NEW=Path('/srv/act/website/build-journey-4d0c0b7-174b8eed')
PIN='2e0b07c24b6b6ab22039c4bcc7f514a68b9e9380f3427de7e89e750320e855f7'
def require(ok,s):
    if not ok:raise SystemExit('STOP '+s)
def prop(key):
    return subprocess.check_output(['/usr/bin/systemctl','show','act-dev-web.service','-p',key,'--value'],timeout=10,text=True,stderr=subprocess.DEVNULL).strip()
def source(cmd):
    for raw in re.findall(r'(?<![\w./-])/(?:etc/act[\w.-]*|run/act[\w.-]*|usr/local|opt/act[\w.-]*|srv/act)/[\w./-]+',cmd):
        p=Path(raw)
        if not p.is_file() or p.resolve()!=p:continue
        st=p.stat()
        if st.st_uid or st.st_mode&0o022 or st.st_size>256000:continue
        b=p.read_bytes()
        if hashlib.sha256(b).hexdigest()==PIN:return b
    raise SystemExit('STOP launcher fingerprint')
SAFE=set('if elif else and or not is in True False None from import def return for raise os stat Path pathlib sys json len str int bool get getuid geteuid getgid getegid st_mode st_uid st_gid st_size S_IMODE S_ISREG S_ISDIR S_ISLNK access W_OK X_OK R_OK F_OK path realpath abspath exists is_dir is_file is_symlink islink isdir isfile readlink resolve samefile lstat owner group parent name environ getenv cwd getcwd chdir execv execve open read_text read_bytes loads items keys startswith endswith split join format RuntimeError SystemExit ValueError'.split())
LITERALS={'.','..','.next','cache','.next/cache','./.next/cache','node_modules','node_modules/next/dist/bin/next','next.config.ts','package.json','CREDENTIALS_DIRECTORY','NODE_ENV','PORT','PATH','HOME','TMPDIR','RUNTIME_DIRECTORY','production','start','127.0.0.1','-p','-H'}
def structure(b):
    ast.parse(b)
    aliases={}
    lines={}
    for t in tokenize.tokenize(io.BytesIO(b).readline):
        v=t.string
        if t.type==tokenize.NAME:
            if v not in SAFE:v=aliases.setdefault(v,'v'+str(len(aliases)+1))
        elif t.type==tokenize.STRING:
            try:x=ast.literal_eval(v)
            except Exception:x=None
            if type(x)==str and x in LITERALS:v=repr(x)
            elif type(x)==str and x.startswith('/run/'):v='<runtime>'
            elif type(x)==str and x.startswith('/srv/act/website/'):v='<website>'
            elif type(x)==str and '.next/cache' in x:v='<cache-path>'
            else:v='<text>'
        elif t.type==tokenize.NUMBER:
            if not re.fullmatch(r'0[oO][0-7]{1,4}|[012]',v):v='<number>'
        elif t.type!=tokenize.OP:continue
        lines.setdefault(t.start[0],[]).append(v)
    return {k:' '.join(v) for k,v in lines.items()}
def owner(uid,web):
    return 'root' if uid==0 else 'web' if uid==web else 'other'
def meta(p,user):
    try:
        l=p.lstat()
        dest=p.resolve(strict=True)
        st=p.stat()
    except OSError as e:return type(e).__name__
    kind='link' if stat.S_ISLNK(l.st_mode) else 'direct'
    if kind=='link':
        kind+='('+('runtime' if dest.is_relative_to('/run') else 'site' if dest.is_relative_to(OLD.parent) else 'other')+')'
    return '/'.join((kind,owner(st.st_uid,user.pw_uid),owner(st.st_gid,user.pw_gid),oct(stat.S_IMODE(st.st_mode))))
def main():
    require(socket.gethostname()=='vps-746cb6a8' and os.getuid()==0,'host')
    require(prop('User')=='act-web' and prop('WorkingDirectory')==str(OLD),'service drift')
    pid=int(prop('MainPID'))
    require(pid>1 and Path('/proc',str(pid),'cwd').resolve()==OLD,'baseline')
    try:
        bus='org.freedesktop.systemd1'
        path='/org/freedesktop/systemd1/unit/act_2ddev_2dweb_2eservice'
        raw=subprocess.check_output(['/usr/bin/busctl','--system','--json=short','get-property',bus,path,bus+'.Service','ExecStart'],timeout=10,stderr=subprocess.DEVNULL)
        cmd=' '.join(json.loads(raw)['data'][0][1])
    except Exception:cmd=prop('ExecStart')
    b=source(cmd)
    print('LAUNCHER_PIN_OK')
    for i,s in structure(b).items():
        if i>=3: print('RULE',i,s)
    user=pwd.getpwnam('act-web')
    print('FORMAT kind/owner/group/mode')
    for rel in ('.','node_modules','node_modules/next/dist/bin/next','.next','.next/cache','.next/BUILD_ID','.next/server','next.config.ts'):
        print(rel,'OLD',meta(OLD/rel,user),'R1',meta(NEW/rel,user))
    for label,root in [('OLD',OLD),('R1',NEW)]:
        path=root/'.next/cache'
        visible=Path('/proc',str(pid),'root')/str(path)[1:]
        try: print(label,'CACHE_SAME_IN_SERVICE',visible.samefile(path))
        except OSError: print(label,'CACHE_SAME_IN_SERVICE','unconfirmed')
        for part in ('.','.next','.next/cache','node_modules'):
            print(label,part,'WRITE_ACCESS',subprocess.run(['/usr/sbin/runuser','-u','act-web','--','/usr/bin/test','-w',str(root/part)],cwd='/',capture_output=True,timeout=5).returncode==0)
    print('CACHE_SHARED', (OLD/'.next/cache').resolve()==(NEW/'.next/cache').resolve())
    print('READ_ONLY_COMPLETE')
if __name__=='__main__':
    try:main()
    except Exception as e:
        import traceback
        sys.exit('STOP '+type(e).__name__+' lines '+str([f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename==__file__]))
