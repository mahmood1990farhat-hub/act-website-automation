"""OVH R1 only. Run from a root-private directory with the pinned release.py."""
import os, sys, hashlib, fcntl, shutil, subprocess, socket, json, time, re, pwd, tempfile
from pathlib import Path

ROOT=Path('/etc/systemd/system')
SERVICE=('full-api','dev-web','full-confirm')
TIMER='act-schedule.timer'
DOMAIN='airportandcitytransfer.com'
PY='/srv/act/backend/runtimes/recovery-py311-4f3efd47ae20/bin/python'
DIGEST='849299a4a7db3a2b76d75c884e41ec36e7e4c72ff810d762c61eb9f46c873c5f'
RECEIPT='a06111069f6babc349cc08cdb3d1804d3c49a95d63b8bf73b57e8de882323ec8'
phase='input'

def require(ok,msg):
    if not ok:
        raise RuntimeError(msg)

def mark(label):
    global phase
    phase=label
    print(label,flush=True)

def runner(args,timeout=120,**kwargs):
    return subprocess.run(args,timeout=timeout,capture_output=True,check=True,**kwargs).stdout

def ctl(*args):
    return runner(['/usr/bin/systemctl',*args],timeout=240).decode().strip()

def prop(unit,key):
    return ctl('show',unit,'-p',key,'--value')

def unit(name):
    return 'act-'+name+'.service'

def active(name):
    return prop(name,'ActiveState')=='active'

def wait_for(fn,seconds,reason):
    end=time.monotonic()+seconds
    while True:
        if fn(): return
        if time.monotonic()>=end: raise RuntimeError(reason)
        time.sleep(1)

def process_env(name):
    pid=int(prop(unit(name),'MainPID'))
    require(pid>1,'missing process')
    return dict(x.split('=',1) for x in Path('/proc',str(pid),'environ').read_bytes().decode().split(chr(0)) if '=' in x)

def probe(routes):
    peers=routes.endpoints()
    for name,paths in [('full-api',['/api/driver/trips/']),('dev-web',['/en','/ar'])]:
        choices=[k for k,v in peers.items() if v=={name}]
        for addr in choices:
            args=['/usr/bin/curl','-q','--silent','--noproxy','*','--max-time','6','-H','Host: '+DOMAIN,
                  '-H','X-Forwarded-Proto: https','-w','\n%{http_code}']
            if addr.startswith('unix:/'):
                args+=['--unix-socket',addr[5:]]
                host='localhost'
            elif addr.isdigit():
                host='127.0.0.1:'+addr
            else: continue
            try:
                for path in paths:
                    body,_,code=runner(args+['http://'+host+path],timeout=9).rpartition(b'\n')
                    if name=='dev-web':
                        if code!=b'200' or b'/_next/static/' not in body or b'NEXT_HTTP_ERROR_FALLBACK' in body:
                            break
                        asset=re.search(rb'["\x27](/_next/static/[\w./-]+\.(?:css|js))["\x27?]',body)
                        if not asset or b'..' in asset[1] or not runner(args+['http://'+host+asset[1].decode()],timeout=9).endswith(b'\n200'):
                            break
                    elif code not in (b'401',b'403'): break
                else: break
            except subprocess.SubprocessError:
                continue
        else: return False
    return True

def backup():
    name='act-vault.service'
    require(active('act-vault.timer') and prop(name,'ActiveState')=='inactive','backup busy')
    previous=prop(name,'ExecMainExitTimestampMonotonic')
    ctl('start',name)
    require(prop(name,'Result')=='success' and prop(name,'ExecMainStatus')=='0' and
            prop(name,'ExecMainExitTimestampMonotonic') not in ('','0',previous),'backup failed')

def make_paths(record,old=False):
    return {k:v['working_directory' if old else 'proposed'] for k,v in record.items()}

def verify_paths(paths):
    for k,path in paths.items():
        require(prop(unit(k),'WorkingDirectory')==path,'directory mismatch '+k)
        if k!='dev-web':
            import shlex
            entries=[v.split('=',1)[1] for v in shlex.split(prop(unit(k),'Environment')) if v.startswith('PYTHONPATH=')]
            require(len(entries)==1 and entries[0].split(':').count(path)==1,'import path '+k)

def health(paths,routes):
    for k in SERVICE:
        pid=prop(unit(k),'MainPID')
        if not active(unit(k)) or not pid.isdigit() or int(pid)<=1 or Path('/proc',pid,'cwd').resolve()!=Path(paths[k]):
            return False
    return probe(routes)

# Use the API's service identity and current settings. No signal-driven post-migrate jobs.
DJANGO="""
import os,sys
from pathlib import Path
import django
django.setup()
from django.conf import settings
from django.db import connection,transaction
from django.db.migrations.executor import MigrationExecutor
from apps.trips.models import Trip
import apps.trips.models.trip
def ensure(ok,tag):
    if not ok: raise SystemExit('GUARD_'+tag)
ensure(Path(apps.trips.models.trip.__file__).resolve().is_relative_to(Path.cwd()),'SOURCE')
ensure(str(settings.STRIPE_SECRET_KEY).startswith(('sk_test_','rk_test_')),'STRIPE')
ensure(os.getenv('ACT_VERIFIED_PROXIMITY')!='1','FLAG')
with transaction.atomic():
    with connection.cursor() as c:
        c.execute("SET LOCAL lock_timeout = '5s'")
        c.execute("SET LOCAL statement_timeout = '40s'")
        verify=sys.argv[1]=='verify'
        c.execute("SELECT current_database(),inet_server_addr() IS NULL,current_schema(),current_user::regrole::oid,'trips_trip'::regclass::oid,(SELECT oid FROM pg_database WHERE datname=current_database())")
        row=c.fetchone()
        ensure(row[:3]==('act1',True,'public'),'DB')
        c.execute("SELECT to_regclass('public.trips_pickupapproach') IS NOT NULL")
        ensure(c.fetchone()[0]==verify,'TABLE')
    executor=MigrationExecutor(connection)
    executor.loader.check_consistent_history(connection)
    target=('trips','0010_pickup_approach')
    plan=executor.migration_plan(executor.loader.graph.leaf_nodes())
    ensure([(m.app_label,m.name,b) for m,b in plan]==([] if verify else [(*target,False)]),'PLAN')
    def verify_trip():
        trip=Trip.objects.select_related('driver_earning','company_revenue').get(id=39,status='completed',is_paid=True)
        earning=trip.driver_earning
        ensure(trip.started_at and trip.completed_at and trip.completed_at>=trip.started_at,'TIMES')
        ensure(trip.base_driver_id==earning.driver_id and earning.gross_amount==trip.cost and
               earning.net_amount+earning.commission_amount==trip.cost and
               earning.commission_amount==trip.company_revenue.amount,'LEDGERS')
    verify_trip()
    if verify:
        ensure(target in executor.loader.applied_migrations,'RECORD')
        with connection.cursor() as c:
            c.execute('SELECT trip_id,observed_at,delivery_status FROM trips_pickupapproach LIMIT 0')
            c.execute("SELECT has_table_privilege(current_user,'public.trips_pickupapproach','INSERT')")
            ensure(c.fetchone()[0],'INSERT')
print('R1_IDS',*row[3:])
print('MIGRATION_OK')
"""

def django_read(env,paths,verify=False):
    account=pwd.getpwnam('act')
    clean={k:v for k,v in env.items() if not k.startswith(('NOTIFY_','WATCHDOG_','LISTEN_','INVOCATION_','JOURNAL_','SYSTEMD_'))}
    old=paths['full-api'] if verify else str(rel.OLD['backend'])
    parts=clean.get('PYTHONPATH','').split(':')
    require(parts.count(old)==1,'runtime path')
    parts[parts.index(old)]=paths['full-api']
    clean['PYTHONPATH']=':'.join(parts)
    if 'DJANGO_SETTINGS_MODULE' not in clean:
        require(any((Path(p)/'act_ovh.py').is_file() for p in parts),'settings context')
        clean['DJANGO_SETTINGS_MODULE']='act_ovh'
    clean['PWD']=paths['full-api']
    clean['PGOPTIONS']=clean.get('PGOPTIONS','')+' -c default_transaction_read_only=on'
    result=subprocess.run([PY,'-B','-c',DJANGO,'verify' if verify else 'plan'],cwd=paths['full-api'],
                          user=account.pw_uid,group=account.pw_gid,extra_groups=os.getgrouplist('act',account.pw_gid),
                          env=clean,capture_output=True,timeout=90)
    if result.returncode or b'MIGRATION_OK' not in result.stdout:
        code=re.findall(rb'^GUARD_[A-Z_]+$',result.stderr,re.M)
        if code: mark(code[-1].decode())
        else:
            errors=re.findall(rb'^([A-Za-z.]+(?:Error|Exception|Denied)):',result.stderr,re.M)
            if errors: print('DJANGO_ERROR',errors[-1].decode())
        raise RuntimeError('migration refused')

    ids=re.findall(rb'^R1_IDS ([0-9]+) ([0-9]+) ([0-9]+)$',result.stdout,re.M)
    require(len(ids)==1,'database identity')
    return tuple(map(int,ids[0]))

def migration_sql(ids,apply):
    # No application-generated SQL or role names cross the privilege boundary.
    api,trip,db=ids
    require(all(type(i) is int and 0<i<2**32 for i in ids),'database identity')
    begin='BEGIN;' if apply else 'BEGIN READ ONLY;'
    lock='LOCK TABLE public.django_migrations IN SHARE ROW EXCLUSIVE MODE;' if apply else ''
    change="""
        EXECUTE format('CREATE TABLE public.trips_pickupapproach (
            trip_id %s NOT NULL PRIMARY KEY REFERENCES public.trips_trip(id)
                DEFERRABLE INITIALLY DEFERRED,
            observed_at timestamp with time zone NOT NULL,
            delivery_status varchar(20) NOT NULL)', idtype);
        EXECUTE format('ALTER TABLE public.trips_pickupapproach OWNER TO %I',owner_name);
        REVOKE ALL ON TABLE public.trips_pickupapproach FROM PUBLIC;
        EXECUTE format('GRANT SELECT, INSERT ON TABLE public.trips_pickupapproach TO %I',api_name);
        IF NOT has_table_privilege(api_name,'public.trips_pickupapproach','SELECT')
           OR NOT has_table_privilege(api_name,'public.trips_pickupapproach','INSERT')
        THEN RAISE EXCEPTION 'R1 access failed'; END IF;
        INSERT INTO public.django_migrations(app,name,applied)
            VALUES ('trips','0010_pickup_approach',CURRENT_TIMESTAMP);
    """ if apply else ''
    return f"""
    {begin}
    SET LOCAL search_path=pg_catalog;
    SET LOCAL lock_timeout='5s';
    SET LOCAL statement_timeout='40s';
    {lock}
    DO $r1$
    DECLARE api_name name; owner_name name; idtype text;
    BEGIN
        SELECT rolname INTO STRICT api_name FROM pg_roles WHERE oid={api}::oid AND NOT rolsuper;
        SELECT pg_get_userbyid(t.relowner) INTO STRICT owner_name
          FROM pg_class t, pg_class m WHERE t.oid='public.trips_trip'::regclass
          AND m.oid='public.django_migrations'::regclass AND t.relowner=m.relowner;
        SELECT format_type(atttypid,atttypmod) INTO STRICT idtype FROM pg_attribute
          WHERE attrelid='public.trips_trip'::regclass AND attname='id' AND NOT attisdropped;
        IF current_database()<>'act1' OR inet_server_addr() IS NOT NULL
           OR (SELECT oid FROM pg_database WHERE datname=current_database())<>{db}::oid
           OR 'public.trips_trip'::regclass::oid<>{trip}::oid
           OR NOT has_table_privilege({api}::oid,'public.trips_trip','SELECT')
           OR idtype NOT IN ('bigint','integer')
           OR to_regclass('public.trips_pickupapproach') IS NOT NULL
           OR (SELECT count(*) FROM public.django_migrations WHERE app='trips')<>9
           OR NOT EXISTS(SELECT FROM public.django_migrations WHERE app='trips' AND name='0009_journey_timestamps')
           OR EXISTS(SELECT FROM public.django_migrations WHERE app='trips' AND name='0010_pickup_approach')
        THEN RAISE EXCEPTION 'R1 baseline changed'; END IF;
        {change}
    END;
    $r1$;
    COMMIT;
    """

def database_step(ids,apply):
    sql=migration_sql(ids,apply)
    try:
        runner(['/usr/sbin/runuser','-u','postgres','--','/usr/bin/psql','--cluster','15/act',
                '-X','-qAt','-v','ON_ERROR_STOP=1','-d','act1','-f','-'],
               cwd='/',env={'PATH':'/usr/bin:/bin'},input=sql.encode(),timeout=65)
    except subprocess.CalledProcessError:
        raise RuntimeError('0010 database guard or transaction failed') from None
    if apply:
        mark('0010_COMMITTED')

def verify_restart(paths,ids):
    mark('CHECK_RESTARTED_DJANGO')
    require(django_read(process_env('full-api'),paths,True)==ids,'post-migration identity')
    mark('MIGRATION_VERIFIED')

def preserve_v2(paths,entries):
    # Only set aside the two unpublished copies left by the recorded V2 failure.
    log=Path('/root/act-r1-activation.1UGVjrQf/activation.log')
    check_v2_log(log)
    preserve_copies(paths,entries)

def check_v2_log(log):
    require(log.resolve()==log and log.stat().st_uid==0 and log.read_bytes().splitlines()[-4:]==[
        b'INTERRUPTED_AT APPLY_0010',b'RECOVERY',b'PREVIOUS_SERVICE_PATHS_RESTORED',
        b'STOP PREVIOUS_SERVICE_PATHS_RESTORED RuntimeError migration refused'],'unexpected V2 state')

def preserve_copies(paths,entries):
    roots={'backend':Path(paths['full-api']),'web':Path(paths['dev-web'])}
    for name,dst in roots.items():
        require(dst.parent==rel.OLD[name].parent and dst!=rel.OLD[name] and dst.resolve()==dst
                and dst.is_dir() and dst.stat().st_uid==0,'unexpected V2 destination')
    for key,(_,digest) in entries.items():
        area,rest=key.split('/',1)
        f=roots[area]/rest
        require(f.resolve()==f and rel.sha(f.read_bytes())==digest,'V2 file drift')
    build=roots['web']/'.next'
    require(build.resolve()==build and rel.build_digest(build)==DIGEST,'V2 build drift')
    for proc in Path('/proc').glob('[0-9]*/cwd'):
        try: cwd=Path(os.readlink(proc))
        except (FileNotFoundError,ProcessLookupError): continue
        require(not any(cwd.is_relative_to(d) for d in roots.values()),'V2 still in use')
    for dst in roots.values():
        saved=Path(tempfile.mkdtemp(prefix='.r1-unused-',dir=dst.parent))
        dst.rename(saved/dst.name)
    mark('V2_UNUSED_COPIES_PRESERVED')


def copy_release(paths,raw,entries,web):
    roots={'backend':Path(paths['full-api']),'web':Path(paths['dev-web'])}
    for name,dst in roots.items():
        src=rel.OLD[name]
        require(dst.parent==src.parent and dst.parent.resolve()==dst.parent and not os.path.lexists(dst),'destination')
        ignore=shutil.ignore_patterns('__pycache__','*.pyc') if name=='backend' else lambda d,n: {'.next'} if Path(d)==src else set()
        shutil.copytree(src,dst,symlinks=True,ignore=ignore)
    rel.overlay(raw,entries,roots)
    for part in ('package.json','package-lock.json','next.config.ts'):
        require((web/part).read_bytes()==(roots['web']/part).read_bytes(),'website metadata drift')
    def sources(root):
        base=root/'src'
        return {p.relative_to(base):rel.sha(p.read_bytes()) for p in base.rglob('*') if p.is_file()}
    require(sources(web)==sources(roots['web']),'website source drift')
    def modules(root):
        return {p.relative_to(root):rel.sha(p.read_bytes()) for p in root.rglob('*.py') if p.is_file()}
    require(modules(web.parents[2]/'backend')==modules(roots['backend']),'backend source drift')
    output=roots['web']/'.next'
    shutil.copytree(web/'.next',output,symlinks=True,ignore=lambda d,n:{'cache'} if Path(d)==web/'.next' else set())
    require(rel.build_digest(output)==DIGEST,'copy digest')
    for name,dst in roots.items():
        account=pwd.getpwnam('act' if name=='backend' else 'act-web')
        for f in [dst,*dst.rglob('*')]:
            if f.is_symlink(): continue
            os.chown(f,0,account.pw_gid)
            f.chmod(0o750 if f.is_dir() or f.stat().st_mode&0o111 else 0o640)
    cache=output/'cache'
    cache.mkdir(mode=0o700)
    os.chown(cache,account.pw_uid,account.pw_gid)
    for key,(_,digest) in entries.items():
        area,rest=key.split('/',1)
        require(rel.sha((roots[area]/rest).read_bytes())==digest,'installed file')

def stop():
    ctl('stop',TIMER)
    wait_for(lambda:prop(unit('schedule'),'ActiveState')=='inactive',90,'scheduler busy')
    ctl('stop',*[unit(k) for k in SERVICE])
    require(all(not active(unit(k)) for k in SERVICE),'stop failed')

ORIGIN='act-cf-origin.service'

def origin_ready(routes):
    return active(ORIGIN) and routes.endpoints().get('443')=={'cf-origin'}

def ensure_origin(routes):
    # The origin may follow a stopped upstream unit. Restore only the existing unit.
    if not active(ORIGIN):
        mark('START_ORIGIN')
        ctl('start',ORIGIN)
    wait_for(lambda:origin_ready(routes),20,'origin listener')
    mark('ORIGIN_443_READY')

def start(paths,routes,ids=None):
    verify_paths(paths)
    ctl('start',*[unit(k) for k in SERVICE])
    wait_for(lambda:health(paths,routes),50,'health')
    time.sleep(3)
    require(health(paths,routes),'unstable')
    if ids is not None: verify_restart(paths,ids)
    try:
        ensure_origin(routes)
    except Exception:
        if ids is None: ctl('start',TIMER)
        raise
    ctl('start',TIMER)
    require(active(TIMER),'timer')
    require(origin_ready(routes) and health(paths,routes),'final health')

def switch(record,drafts,routes,ids,undo=False):
    old,new=make_paths(record,True),make_paths(record)
    changed=False
    try:
        mark('DRAIN')
        stop()
        if not undo:
            mark('APPLY_0010')
            require(rel.schema_check(),'changed database')
            database_step(ids,True)
        mark('SWITCH_UNITS')
        rel.switch_files(ROOT,drafts,undo)
        changed=True
        ctl('daemon-reload')
        mark('VERIFY_SERVICES')
        start(old if undo else new,routes,ids)
    except BaseException:
        failed=phase
        print('INTERRUPTED_AT',failed,flush=True)
        mark('RECOVERY')
        if changed:
            stop()
            rel.switch_files(ROOT,drafts,not undo)
            ctl('daemon-reload')
        start(new if undo else old,routes)
        mark('PREVIOUS_SERVICE_PATHS_RESTORED')
        raise
    mark('R1_REVERTED' if undo else 'R1_ACTIVATED_HEALTHY')

def main():
    global rel
    require(os.getuid()==0 and socket.gethostname()=='vps-746cb6a8','host')
    require(len(sys.argv)==3 and sys.argv[1] in ('--retry-v2','--rollback'),'mode')
    undo=sys.argv[1]=='--rollback'
    os.umask(0o077)
    lock=open('/run/act-r1-deploy.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    import types
    rel=types.ModuleType('r1')
    raw=Path(__file__).with_name('release.py').read_bytes()
    require(hashlib.sha256(raw).hexdigest()=='b8e62f24be96a3a51d97e305b6f153a7b0f0e6b41bf6f2e843ab7a2c8eadddcc','release helper')
    exec(compile(raw,'release.py','exec'),rel.__dict__)
    out=Path(sys.argv[2])
    require(re.fullmatch('/var/tmp/act-r1-[a-z0-9_]{8}',str(out)),'folder')
    for d in (out,rel.BUNDLE):
        require(d.resolve(strict=True)==d and d.stat().st_uid==0 and d.stat().st_mode&0o077==0,'private path')
    b,c,s,r=[rel.helper(n,out,True) for n in rel.TOOLS]
    record,entries=c.package(rel.BUNDLE,rel.INDEX)
    drafts={k:c.read(rel.BUNDLE/('act-'+k+'.proposed')) for k in record}
    old,new=make_paths(record,True),make_paths(record)
    for k,item in record.items():
        require(rel.sha(drafts[k])==item['remove_only_if_matching'],'snippet')
        for path,digest in item['source_hashes'].items():
            require(rel.sha(c.read(Path(path)))==digest,'configuration changed')
    if undo:
        verify_paths(new)
        for k,data in drafts.items():
            require(c.read(ROOT/(unit(k)+'.d')/b.NAME)==data,'override conflict')
        switch(record,drafts,r,None,True)
        return
    mark('CHECK_RECEIPT')
    c.service_check(record)
    receipt=c.read(out/'receipt.json')
    require(rel.sha(receipt)==RECEIPT,'receipt')
    web=out/'root/work/web'
    require(web.resolve()==web and (web/'.next').resolve()==web/'.next','build path')
    require(json.loads(receipt)==dict(index=rel.INDEX,files=entries,outputs=DIGEST,
        build=rel.sha(c.read(web/'.next/BUILD_ID'))) and rel.build_digest(web/'.next')==DIGEST,'digest')
    archive,_=b.validated(rel.BUNDLE,rel.OLD)
    for k in record:
        proposed,_,_=b.snapshot(k,old[k],new[k],c.show,r.preview)
        require(proposed.encode()==drafts[k],'proposal')
    startup=prop(unit('full-api'),'ExecStartPre')
    hook=re.search(r'\s(/[A-Za-z0-9_./-]+\.py)(?:\s|$)',startup)
    require(hook and rel.sha(c.read(Path(hook[1]).resolve()))=='f78ce978bb97783660ce3d3a3fdec870ed5c640e9a5fd0f0b654ace1a2625f70','hook')
    require(shutil.disk_usage('/srv/act').free>8*1024**3,'space')
    mark('CHECK_BASELINE')
    require(active(TIMER) and health(old,r),'previous health')
    ensure_origin(r)
    require(rel.schema_check(),'database')
    values=rel.public_config(rel.OLD['web'],process_env('dev-web'))
    require(rel.public_parity(rel.OLD['web'],values)==rel.public_parity(web,values),'public config')
    env=process_env('full-api')
    verify_paths(old)
    preserve_v2(new,entries)
    mark('PREPARE_VERSIONED_PATHS')
    # No automatic deletion. Set failed, unused copies aside to allow retry.
    try:
        copy_release(new,archive,entries,web)
        mark('CHECK_DJANGO_PLAN')
        ids=django_read(env,new)
        database_step(ids,False)
        mark('RUN_ENCRYPTED_BACKUP')
        backup()
        c.service_check(record)
        b.validated(rel.BUNDLE,rel.OLD)
        require(rel.schema_check() and health(old,r) and origin_ready(r),'recheck')
    except BaseException:
        for name in ('full-api','dev-web'):
            p=Path(new[name])
            if p.is_dir() and not p.is_symlink() and p.stat().st_uid==0 and p.resolve()==p:
                dest=Path(tempfile.mkdtemp(prefix='.r1-unused-',dir=p.parent))
                p.rename(dest/p.name)
        raise
    mark('RECOVERY_FILES')
    recovery=Path(tempfile.mkdtemp(prefix='act-r1-recovery-',dir='/root'))
    for name in ('activate.py','release.py'):
        shutil.copyfile(Path(__file__).with_name(name),recovery/name)
    (recovery/'rollback').write_text('#!/bin/sh\nexec /usr/bin/python3 -IB '+str(recovery/'activate.py')+' --rollback '+str(out)+'\n')
    (recovery/'rollback').chmod(0o700)
    print('RECOVERY_DIRECTORY',recovery,flush=True)
    mark('FINAL_DJANGO_PLAN')
    require(django_read(process_env('full-api'),new)==ids,'pre-drain identity')
    switch(record,drafts,r,ids)

if __name__=='__main__':
    try:
        main()
    except Exception as e:
        print('STOP',phase,type(e).__name__,str(e) if type(e)==RuntimeError else '',flush=True)
        sys.exit(1)
