"""Build and verify R1 privately using pinned OVH tools. Does not switch traffic."""
import hashlib, io, json, os, re, shutil, socket, subprocess, sys, tarfile, tempfile, urllib.request
from pathlib import Path
from types import SimpleNamespace

PIN='a086e2af5943b02ec90a22c07d8a62383a2df50d'
BASE='https://raw.githubusercontent.com/mahmood1990farhat-hub/act-website-automation/'+PIN+'/ops/ovh_journey_20261229/'
TOOLS={'bundle':'2d08b7cd313dd38cd386064ba68ea155d45b044cc6f35148cb30a7eba08deb96',
       'candidate_check':'30c817ee0004a31fbcd725400b1299640741649b0bc61567c64fdb52be01caaa',
       'stage':'83f65f4c2a381ec59bab29fb3429ce519e9f4c3f9bd7f646715a3d372d5964cf',
       'routes':'1aea4fee099ed1f8f54d93b11b2c14a20566fcde99ed1ce244938391a2b8f163'}
BUNDLE=Path('/var/tmp/act-switch-review-9pv7nbn6')
INDEX='ec8c524e733c0fd1d911756c64a782c4ea4f540895497220d3a5c9f577baa0a0'
NODE=Path('/srv/act/website/runtimes/recovery-node24-45c1dfa1aa48/node')
OLD={'backend':Path('/srv/act/backend/releases/20261215-c1638d3'),
     'web':Path('/srv/act/website/build-20261225-4c69a03')}
phase='inputs'

def check(ok,reason):
    if not ok:
        raise SystemExit('STOP '+reason)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def helper(name,folder,local=False):
    path=folder/(name+'.py')
    if not local:
        with urllib.request.urlopen(BASE+path.name,timeout=60) as r:
            raw=r.read(200000)
        check(sha(raw)==TOOLS[name],'download '+name)
        path.write_bytes(raw)
    raw=path.read_bytes()
    check(sha(raw)==TOOLS[name],'helper '+name)
    scope=dict(__name__='pinned_'+name,__file__=str(path))
    exec(compile(raw,str(path),'exec'),scope)
    return SimpleNamespace(**scope)

def overlay(raw,entries,roots):
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
        for key,(before,after) in entries.items():
            area,rel=key.split('/',1)
            path=roots[area]/rel
            check(path.resolve()==path and path.is_relative_to(roots[area]),'linked destination')
            check((not os.path.lexists(path)) if before is None else sha(path.read_bytes())==before,'source drift')
            data=archive.extractfile(key).read()
            check(sha(data)==after,'payload')
            if area=='backend':
                compile(data,rel,'exec')
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
            check(sha(path.read_bytes())==after,'copy')

def public_config(web,env):
    # Never pass the full service environment to a build.
    values={k:v for k,v in env.items() if re.fullmatch('NEXT_PUBLIC_[A-Z0-9_]+',k)}
    for suffix in ('.env.production.local','.env.local','.env.production','.env'):
        path=web/suffix
        if not path.is_file():
            continue
        check(path.resolve().is_relative_to(web.parent),'dotenv location')
        for line in path.read_text().splitlines():
            m=re.fullmatch(r'\s*(?:export\s+)?(NEXT_PUBLIC_[A-Z0-9_]+)\s*=\s*(.*?)\s*',line)
            if not m or m[1] in values:
                continue
            val=m[2]
            if len(val)>1 and val[0] in (chr(34),chr(39)) and val[-1]==val[0]:
                val=val[1:-1]
            check(not any(c in val for c in ('#','$','\\')),'complex public setting')
            values[m[1]]=val
    check(not any(re.search('SECRET|PASSWORD|PRIVATE_KEY|ACCESS_TOKEN',k) or
                  re.search('sk_(live|test)_|pk_live_|BEGIN PRIVATE',v) for k,v in values.items()),'unsafe build configuration')
    return values

def public_parity(web,values):
    keys=set()
    used=set()
    static=web/'.next/static'
    check(static.is_dir() and static.resolve()==static,'static path')
    for f in static.rglob('*.js'):
        check(f.resolve()==f and f.is_file(),'static link')
        data=f.read_bytes()
        keys.update(re.findall(rb'\b(?:pk_(?:test|live)_[a-zA-Z0-9]+|AIza[0-9a-zA-Z_-]{35})',data))
        used.update(k for k,v in values.items() if len(v)>=8 and v.encode() in data)
    return keys,used

def build(jail,values,probe):
    web=jail/'work/web'
    for name in ('tmp','run','etc','usr','dev','proc','sys','tools'):
        (jail/name).mkdir()
        (jail/name).chmod(0o1777 if name=='tmp' else 0o755)
    for name in ('bin','sbin','lib','lib64'):
        (jail/name).symlink_to('usr/'+name)
    for name in ('ld.so.cache','hosts','nsswitch.conf'):
        shutil.copyfile('/etc/'+name,jail/'etc'/name)
        (jail/'etc'/name).chmod(0o644)
    shutil.copyfile(NODE,jail/'node')
    (jail/'node').chmod(0o755)
    (jail/'tools/node').symlink_to('../node')
    shutil.copyfile(probe,jail/'probe.py')
    (jail/'probe.py').chmod(0o644)
    jail.chmod(0o755)
    (jail/'work').chmod(0o755)
    for p in [web,*web.rglob('*')]:
        if not p.is_symlink():
            os.chown(p,65534,65534)
            p.chmod(0o700 if p.is_dir() or p.stat().st_mode & 0o111 else 0o600)
    props=['RootDirectory='+str(jail),'User=nobody','Group=nogroup','PrivateNetwork=yes','PrivateDevices=yes',
           'MountAPIVFS=yes','ProtectProc=invisible','NoNewPrivileges=yes','CapabilityBoundingSet=',
           'RestrictNamespaces=yes','RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK',
           'WorkingDirectory=/work/web','MemoryMax=4G','CPUQuota=180%','TasksMax=350','RuntimeMaxSec=1200',
           'LimitCORE=0','UMask=0077','Nice=15']
    def run(ro,cmd,stdin=None):
        binds='BindReadOnlyPaths=/usr'+(' '+str(web)+':/work/web' if ro else '')
        return subprocess.run(['/usr/bin/systemd-run','--wait','--pipe','--collect','--quiet']+
            ['--property='+p for p in props+[binds]]+['/usr/bin/env','-i','/usr/bin/python3','-IB']+cmd,
            input=stdin,capture_output=True,timeout=1280)
    script="""import json,os,sys
assert os.getuid()!=0 and os.readlink('/proc/self/ns/net')!=sys.argv[1]
env=json.load(sys.stdin)
env.update(PATH='/tools:/usr/bin:/bin',HOME='/tmp',NEXT_TELEMETRY_DISABLED='1',CI='1',NODE_ENV='production')
os.execve('/node',['/node','node_modules/next/dist/bin/next','build'],env)
"""
    ns=os.readlink('/proc/self/ns/net')
    print('BUILDING_PRIVATE_R1',flush=True)
    result=run(False,['-c',script,ns],json.dumps(values).encode())
    if result.returncode:
        out=result.stdout+result.stderr
        print('BUILD_DIAGNOSTICS',[s for s in ('Type error','EACCES','ENOENT','Module not found','Failed to compile','out of memory','Turbopack','fetch failed') if s.encode() in out])
    check(result.returncode==0 and (web/'.next/BUILD_ID').is_file(),'private build')
    result=run(True,['/probe.py','--inside',ns],b'')
    check(result.returncode==0 and result.stdout.count(b'locale_tag True')==2,'private HTTP')
    print('PRIVATE_BUILD_EN_AR_STATIC_ADDRESS_OK')

def switch_files(root, drafts, reverse=False):
    # The caller must isolate service traffic and serialize the release.
    check(set(drafts)=={'full-api','full-confirm','dev-web','schedule'},'unexpected units')
    paths={}
    for unit,data in drafts.items():
        path=root/('act-'+unit+'.service.d')/'zz-act-journey.conf'
        check(path.resolve()==path,'unsafe override path')
        if reverse:
            check(path.is_file() and path.read_bytes()==data,'override drift '+unit)
        else:
            check(not os.path.lexists(path),'existing override '+unit)
        paths[path]=data
    changed=[]
    try:
        for path,data in paths.items():
            if reverse:
                path.unlink()
                changed.append(path)
            else:
                path.parent.mkdir(exist_ok=True,mode=0o755)
                with path.open('xb') as f:
                    changed.append(path)
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
    except BaseException:
        for path in reversed(changed):
            if reverse:
                with path.open('xb') as f:
                    f.write(paths[path])
            elif path.read_bytes()==paths[path]:
                path.unlink()
        raise

# R1 only. Six owner-confirmed test bookings. Never modify trip rows.
# Match local pickup date/time and assignment presence as well as ID.
REVIEWED_TESTS = frozenset({
    '758307803c6c649a071a3980386829e315b702f79fec78e9dd990db3cb40f1f7',
    '56c7a8708e3ed492631b4f3a893cb951e00c4fc31816d6109fb6c1361caba83d',
    'd23a5da023fd40e39c15ff12a39efa090a660a1f1a501eb602457b6ea5166a03',
    'd0a2a1c6b5caa157e82cd7b9890af0efb2507f42ab86e37a8622b2275ee5cc17',
    '1b253694db5a3eb24135b7e924288ab48f7e7131fa84574cc0d91f3aab9702e1',
    '511d3d867599ff05dbbf5e889456ba500d86c81dfabee361a94abf60464e3ada',
})

def outstanding(rows):
    check(isinstance(rows,list),'journey snapshot')
    blocked=[]
    for row in rows:
        trip,date,status,unstarted,unfinished,elapsed,clock,assigned=row
        fingerprint=sha(f'{trip}|{date}|{clock}|{assigned}'.encode())
        if (status=='driver_on_the_way' and unstarted is True and unfinished is True
            and elapsed is True and fingerprint in REVIEWED_TESTS):
            continue
        blocked.append(trip)
    return blocked

def schema_check(after=False):
    query="""BEGIN READ ONLY;
    SELECT current_setting('transaction_read_only'),current_database()='act1',
      (SELECT count(*) FROM django_migrations WHERE app='trips'),
      EXISTS(SELECT FROM django_migrations WHERE app='trips' AND name='0009_journey_timestamps'),
      to_regclass('public.trips_pickupapproach') IS NULL,
      (SELECT coalesce(json_agg(json_build_array(id,to_char(trip_date,'YYYY-MM-DD'),status,
        started_at IS NULL,completed_at IS NULL,(trip_date + trip_time) < (now() AT TIME ZONE 'Europe/London'),
        trip_time::text,base_driver_id IS NOT NULL)
        ORDER BY id),'[]'::json) FROM trips_trip WHERE status IN ('active','driver_on_the_way')),
      (SELECT count(*) FROM trips_trip WHERE id=39 AND status='completed' AND is_paid),
      pg_get_userbyid(c.relowner)=pg_get_userbyid(d.relowner)
    FROM pg_class c, pg_class d WHERE c.oid='public.trips_trip'::regclass
      AND d.oid='public.django_migrations'::regclass;
    ROLLBACK;"""
    expected=['on','t','9','t','t','0','1','t']
    if after:
        query=query.replace("to_regclass('public.trips_pickupapproach') IS NULL", """(
          to_regclass('public.trips_pickupapproach') IS NOT NULL
          AND (SELECT count(*) FROM django_migrations WHERE app='trips' AND name='0010_pickup_approach')=1
          AND (SELECT relowner FROM pg_class WHERE oid='public.trips_pickupapproach'::regclass)=c.relowner
          AND NOT EXISTS (SELECT FROM public.trips_pickupapproach))""")
        expected[2]='10'
    result=subprocess.run(['/usr/sbin/runuser','-u','postgres','--','/usr/bin/psql','--cluster','15/act',
            '-X','-qAt','-v','ON_ERROR_STOP=1','-d','act1','-c',query],cwd='/',timeout=20,
            env={'PATH':'/usr/bin:/bin','PGOPTIONS':'-c default_transaction_read_only=on -c statement_timeout=8000'},
            capture_output=True,text=True)
    fields=result.stdout.strip().split('|')
    if result.returncode or len(fields)!=8:
        print('SCHEMA_REQUIRES_LOCAL_CLUSTER_CONTEXT')
        return False
    try:
        rows=json.loads(fields[5])
        if not isinstance(rows,list):
            return False
        pending=outstanding(rows)
    except (TypeError,ValueError):
        return False
    print('REVIEWED_TESTS_UNCHANGED',len(rows)-len(pending),'REVIEW_REQUIRED',len(pending))
    fields[5]=str(len(pending))
    print('MIGRATIONS_READY',fields[:5]==expected[:5],'IN_PROGRESS',fields[5] if fields[5].isdigit() else '?',
          'TRIP39_OK',fields[6]=='1','SAME_TABLE_OWNER',fields[7]=='t')
    return fields==expected

def reuse(folder):
    out=Path(folder)
    check(re.fullmatch(r'/var/tmp/act-r1-[a-z0-9_]{8}',folder) and out.resolve(strict=True)==out
          and out.is_dir() and out.stat().st_uid==0 and out.stat().st_mode & 0o077==0,'private R1 path')
    for rel in ('backend','root/work/web','root/work/web/.next/static','mock-systemd'):
        p=out/rel
        check(p.resolve(strict=True)==p and p.is_dir(),'candidate directory')
    check(not os.path.lexists(out/'receipt.json'),'already recorded')
    return out

def build_digest(base):
    # Record build outputs independently of the operational readiness check.
    digest=hashlib.sha256()
    for p in sorted(base.rglob('*')):
        rel=p.relative_to(base)
        if rel.parts[0]=='cache':
            continue
        check(not p.is_symlink(),'linked build artifact')
        if p.is_dir():
            continue
        check(p.is_file(),'unexpected build artifact')
        digest.update(os.fsencode(rel)+bytes(1))
        with p.open('rb') as f:
            digest.update(hashlib.file_digest(f,'sha256').digest())
    return digest.hexdigest()

def record_candidate(out,receipt,ready):
    # A build record alone must never clear a service switch.
    name='receipt.json' if ready else 'candidate-only.json'
    encoded=json.dumps(receipt,sort_keys=True).encode()
    path=out/name
    if os.path.lexists(path):
        check(not path.is_symlink() and path.is_file() and path.read_bytes()==encoded,'receipt drift')
    else:
        with path.open('xb') as stream:
            stream.write(encoded)
    check(ready,'database preconditions')
    print('R1_RECEIPT',sha(encoded))
    print('R1_BUILT_AND_CHECKED_NO_ACTIVATION')

def main():
    global phase
    check(os.getuid()==0 and socket.gethostname()=='vps-746cb6a8','host or user')
    os.umask(0o077)
    check(BUNDLE.resolve()==BUNDLE and BUNDLE.stat().st_uid==0 and BUNDLE.stat().st_mode&0o077==0,'private bundle')
    check(shutil.disk_usage(BUNDLE).free>8*1024**3,'space')
    resume=len(sys.argv)==3 and sys.argv[1]=='--resume'
    check(resume or len(sys.argv)==1,'arguments')
    out=reuse(sys.argv[2]) if resume else Path(tempfile.mkdtemp(prefix='act-r1-',dir='/var/tmp'))
    print('PRIVATE_R1',out,flush=True)
    b,c,s,r=[helper(n,out,local=resume) for n in TOOLS]
    record,entries=c.package(BUNDLE,INDEX)
    c.service_check(record)
    raw,_=b.validated(BUNDLE,OLD)
    phase='rollback preflight'
    for unit,item in record.items():
        area='web' if unit=='dev-web' else 'backend'
        old,new=item['working_directory'],item['proposed']
        check(Path(old)==OLD[area] and not os.path.lexists(new),'release drift')
        proposed,previous,_=b.snapshot(unit,old,new,c.show,r.preview)
        check(proposed==(BUNDLE/('act-'+unit+'.proposed')).read_text() and
              previous==(BUNDLE/('act-'+unit+'.before')).read_text(),'override drift')
    scratch=out/'mock-systemd'
    scratch.mkdir(exist_ok=resume)
    drafts={u:c.read(BUNDLE/('act-'+u+'.proposed')) for u in record}
    switch_files(scratch,drafts)
    switch_files(scratch,drafts,True)
    check(not list(scratch.rglob('*.conf')),'reverse failed')
    print('FOUR_SERVICE_SWITCH_AND_REVERSE_MATCH')
    phase='schema'
    ready=schema_check()
    phase='runtime'
    def env(unit):
        pid=int(c.show(unit,'MainPID'))
        check(pid>1 and Path('/proc/'+str(pid)+'/cwd').resolve()==Path(record[unit]['working_directory']),'process drift')
        return dict(x.split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().decode().split(chr(0)) if '=' in x)
    api=env('full-api')
    check(api.get('ACT_VERIFIED_PROXIMITY')!='1' and not any(v.startswith(('sk_live_','rk_live_')) for v in api.values()),'unexpected live flag')
    values=public_config(OLD['web'],env('dev-web'))
    keys,used=public_parity(OLD['web'],values)
    print('PUBLIC_CONFIG_COUNT',len(values),'COMPILED_MATCH_COUNT',len(used),'TEST_KEY_PRESENT',any(k.startswith(b'pk_test_') for k in keys))
    check(not any(k.startswith(b'pk_live_') for k in keys),'live checkout')
    phase='private copy'
    jail=out/'root'
    web=jail/'work/web'
    roots={'backend':out/'backend','web':web}
    if resume:
        check(c.read(web/'.next/BUILD_ID').strip(),'missing build')
        print('REUSING_PRIVATE_BUILD')
    else:
        web.parent.mkdir(parents=True)
        modules=s.dependency_root(OLD['web'],OLD['web'].parent)
        check(not s.copy_sources(OLD['web'],web,False,modules),'web omissions')
        shutil.copytree(OLD['backend'],roots['backend'],symlinks=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        overlay(raw,entries,roots)
        print('R1_OVERLAY_VERIFIED',len(entries),flush=True)
        phase='build'
        build(jail,values,out/'candidate_check.py')
    phase='verification'
    fresh,newused=public_parity(web,values)
    print('PUBLIC_KEYS_MATCH',keys==fresh,'SETTINGS_MATCH',used==newused,'MAP_KEY_PRESENT',any(k.startswith(b'AIza') for k in fresh))
    check(keys==fresh and used==newused and any(k.startswith(b'pk_test_') for k in keys)
          and any(k.startswith(b'AIza') for k in keys),'public build parity')
    for key,(_,expected) in entries.items():
        area,rel=key.split('/',1)
        check(sha(c.read(roots[area]/rel))==expected,'post-build drift')
    c.service_check(record)
    b.validated(BUNDLE,OLD)
    receipt={'index':INDEX,'build':sha(c.read(web/'.next/BUILD_ID')),'files':entries}
    digest=build_digest(web/'.next')
    print('R1_BUILD_DIGEST',digest,flush=True)
    candidate=out/'candidate-only.json'
    if os.path.lexists(candidate):
        check(c.read(candidate)==json.dumps(dict(receipt,outputs=digest),sort_keys=True).encode(),'candidate drift')
    record_candidate(out,dict(receipt,outputs=digest),ready)

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('STOP',phase,type(exc).__name__,getattr(exc,'errno',None),'line',__import__('traceback').extract_tb(exc.__traceback__)[-1].lineno)
        sys.exit(1)
