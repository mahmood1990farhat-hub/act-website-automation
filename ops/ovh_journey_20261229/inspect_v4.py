"""Inspect the retained V4 interval. No service operations or application imports."""
from pathlib import Path
import json, os, re, socket, subprocess, sys
from collections import Counter

LOG=Path('/root/act-r1-activation.RM313rvj/activation.log')
ROLL=Path('/root/act-r1-recovery-8scg_0bd/rollback')
B=Path('/srv/act/backend/releases/journey-b08ad81-174b8eed')
W=Path('/srv/act/website/build-journey-4d0c0b7-174b8eed')
TAGS={
 'ready':r'ready in|listening on|starting server at|application startup complete|started act',
 'exit':r'main process exited|failed with result|failed to start|status=[1-9]',
 'restart':r'scheduled restart|start request repeated',
 'denied':r'permission denied|eacces|permissionerror|operation not permitted',
 'missing':r'enoent|no such file|filenotfound|not found',
 'import':r'cannot find module|module_not_found|modulenotfound|importerror',
 'build':r'production build|build_id|prerender-manifest',
 'write':r'read.only file system|erofs|failed to write',
 'address':r'eaddrinuse|address already in use|cannot assign requested',
 'db':r'programmingerror|operationalerror|databaseerror|relation .*does not exist',
 'runtime':r'runtimeerror|improperlyconfigured',
 'trace':r'traceback|uncaught exception|unhandledrejection|typeerror|referenceerror',
 'cwd':r'chdir|working directory',
 'mount':r'namespace|failed to mount',
 'oom':r'out of memory|oom.kill',
 'socket':r'connection refused|broken pipe',
 'timeout':r'timed out|timeout',
 'stopped':r'deactivated successfully|stopped act',
}
def run(args,**kw):
    return subprocess.run(args,cwd='/',capture_output=True,text=True,errors='replace',timeout=35,
                          env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C'},**kw)
def classify(messages):
    tags=Counter()
    for msg in messages:
        if not isinstance(msg,str): continue
        for key,pattern in TAGS.items():
            if re.search(pattern,msg,re.I): tags[key]+=1
        m=re.search(r'GET\s+(/api/driver/trips/|/en|/ar|/_next/static/[^\s"]+)(?: HTTP/[0-9.]+)?[" ]+([1-5]\d\d)\b',msg)
        if m:
            path='asset' if m[1].startswith('/_next/') else m[1]
            tags[path+'_'+m[2]]+=1
        if re.search(TAGS['denied']+'|'+TAGS['missing']+'|'+TAGS['import'],msg,re.I):
            for part in ('node_modules','.next','next.config','cache','static','firebase','settings','/run/','/etc/','/srv/','/tmp/','python'):
                if part in msg.lower(): tags['location_'+part]+=1
    return dict(tags)
def journal(name,start,end):
    r=run(['/usr/bin/journalctl','--no-pager','-o','json','--output-fields=MESSAGE,_SYSTEMD_INVOCATION_ID',
           '--since=@'+str(start),'--until=@'+str(end),'-u',name,'-n','2500'])
    groups={}
    for line in r.stdout.splitlines():
        try: row=json.loads(line)
        except ValueError: continue
        groups.setdefault(row.get('_SYSTEMD_INVOCATION_ID') or 'manager',[]).append(row.get('MESSAGE',''))
    print(name,'journal_exit',r.returncode,'groups',len(groups))
    for i,(key,msgs) in enumerate(groups.items()):
        print('manager' if key=='manager' else 'run'+str(i),'lines',len(msgs),classify(msgs))
def check_db():
    sql="""BEGIN READ ONLY;
    SELECT (SELECT count(*) FROM public.django_migrations WHERE app='trips' AND name='0010_pickup_approach'),
    to_regclass('public.trips_pickupapproach') IS NOT NULL,
    (SELECT count(*) FROM public.trips_pickupapproach),
    (SELECT count(*) FROM public.trips_trip WHERE id=39 AND status='completed' AND is_paid),
    (SELECT count(*) FROM public.trips_trip WHERE status IN ('active','driver_on_the_way'));
    ROLLBACK;"""
    r=run(['/usr/sbin/runuser','-u','postgres','--','/usr/bin/psql','--cluster','15/act','-X','-qAt','-v','ON_ERROR_STOP=1','-d','act1','-c',sql])
    out=r.stdout.strip()
    print('DB 0010|table|approach_rows|trip39_paid_completed|in_progress',out if not r.returncode and re.fullmatch(r'\d+\|[tf]\|\d+\|\d+\|\d+',out) else 'unconfirmed')
def main():
    if os.getuid()!=0 or socket.gethostname()!='vps-746cb6a8': sys.exit('STOP host')
    if not LOG.is_file() or not ROLL.is_file(): sys.exit('STOP evidence absent')
    data=LOG.read_bytes()
    if not all(x in data for x in (b'0010_COMMITTED',b'INTERRUPTED_AT VERIFY_SERVICES',b'PREVIOUS_SERVICE_PATHS_RESTORED')): sys.exit('STOP state')
    start=int(ROLL.stat().st_mtime)-2
    end=int(LOG.stat().st_mtime)+2
    if not 0<end-start<3600: sys.exit('STOP interval')
    print('V4_INTERVAL_SECONDS',end-start)
    check_db()
    for short in ('full-api','full-confirm','dev-web','cf-origin'):
        unit='act-'+short+'.service'
        journal(unit,start,end)
        paths=run(['/usr/bin/systemctl','show',unit,'-p','ExecStart','-p','ExecStartPre','-p','BindPaths','-p','ReadOnlyPaths','-p','ReadWritePaths','-p','InaccessiblePaths','-p','Environment','-p','BindReadOnlyPaths','-p','ExecPaths','-p','NoExecPaths']).stdout
        print(short,'old_path_directives',[line.partition('=')[0] for line in paths.splitlines() if re.match(r'^[A-Za-z]+=',line) and ('20261215-c1638d3' in line or 'build-20261225-4c69a03' in line)])
    for user,root,items in [('act',B,['manage.py','apps/trips/models/trip.py','apps/trips/migrations/0010_pickup_approach.py']),('act-web',W,['.next/BUILD_ID','.next/server','.next/static','node_modules/next/dist/bin/next','node_modules/.bin/next','package.json','next.config.ts'])]:
        checks={}
        for f in items:
            flag='-x' if f.endswith('/next') or (root/f).is_dir() else '-r'
            checks[f]=run(['/usr/sbin/runuser','-u',user,'--','/usr/bin/test',flag,str(root/f)]).returncode==0
        print(user,'candidate_access',checks)
    print('V4_READ_ONLY_COMPLETE')
if __name__=='__main__': main()
