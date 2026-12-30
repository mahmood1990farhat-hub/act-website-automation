"""Verify the private package and exercise the existing isolated Next build."""
import ast
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

UNITS = ('full-api','full-confirm','schedule','dev-web')
phase = 'input'


def check(value, message):
    if not value:
        raise SystemExit('STOP '+message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, limit=4000000):
    check(path.resolve(strict=True)==path and path.is_file() and path.stat().st_size<=limit,
          'unexpected file')
    return path.read_bytes()


def show(unit, key):
    return subprocess.run(['/usr/bin/systemctl','show','act-'+unit+'.service','-p',key,'--value'],
                          capture_output=True,text=True,check=True,timeout=10).stdout.strip()


def package(root, expected):
    idx=read(root/'SHA256SUMS')
    check(sha(idx)==expected,'index mismatch')
    files={}
    for row in idx.decode().splitlines():
        digest,name=row.split('  ',1)
        check(not Path(name).is_absolute() and '..' not in Path(name).parts and name not in files,'bad index')
        files[name]=read(root/name)
        check(sha(files[name])==digest,'bundle changed')
    check(sha(files['journey.tar'])=='174b8eed31b1fc72a31ea7d3fce90f25a5c97c820b3e91ffcc75ff7898f914e4','archive mismatch')
    return json.loads(files['rollback.json']),json.loads(files['files.json'])


def service_check(record):
    check(set(record)==set(UNITS),'service set')
    for unit in UNITS:
        rec=record[unit]
        current=[show(unit,'FragmentPath')]+show(unit,'DropInPaths').split()
        check(set(current)==set(rec['source_hashes']) and show(unit,'NeedDaemonReload')=='no','unit drift '+unit)
        check(show(unit,'WorkingDirectory')==rec['working_directory'],'working directory changed')
        for name in current:
            check(sha(read(Path(name)))==rec['source_hashes'][name],'configuration drift '+unit)


def classify(source):
    try:
        tree=ast.parse(source)
    except (ValueError,SyntaxError):
        return ['unparsed']
    labels=set()
    groups={'files':{'open','read_text','read_bytes','exists','is_file','stat','access'},
            'write':{'write','write_text','write_bytes','unlink','remove','replace','mkdir','chmod','chown','rename'},
            'process':{'run','system','Popen','exec','eval','call','execv','check_call'},
            'database':{'execute','cursor','migrate','call_command','execute_from_command_line'},
            'network':{'connect','create_connection','urlopen','send','sendmail','send_message','post'},
            'startup':{'setup','initialize_app','get_asgi_application','get_wsgi_application'},
            'pause':{'sleep','wait'}, 'checks':{'getenv','get','exit','loads','load','print','Path','len','str','int','bool'}}
    for item in ast.walk(tree):
        if isinstance(item,ast.Call):
            fn=getattr(item.func,'id',getattr(item.func,'attr',''))
            labels.add(next((k for k,v in groups.items() if fn in v),'other'))
    return sorted(labels) or ['no_calls']


def startup(cmd, cwd):
    # Never output command lines, source, environment, file names or arguments.
    if cmd.count('argv[]=')!=1:
        return 'unknown',['review']
    args=cmd.split('argv[]=',1)[1].split(' ; ignore_errors=',1)[0]
    inline=re.search(r'\s-c\s+(.+)',args,re.S)
    if inline:
        return 'inline',classify(inline[1])
    if re.search(r'\s-m\s+',args):
        return 'module',['review']
    m=re.search(r'\s([A-Za-z0-9_./-]+\.py)(?:\s|$)',args)
    if m:
        path=(cwd/m[1]).resolve()
        if path.is_relative_to('/srv/act/backend') or re.match(r'^/etc/act-[^/]+/',str(path)):
            if path.is_file() and path.stat().st_size<=200000:
                return 'script',classify(read(path))
    return 'other',['review']


def request(port,path):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=15)
    try:
        conn.request('GET',path,headers={'Accept-Encoding':'identity'})
        response=conn.getresponse()
        return response.status,response.getheader('Content-Type',''),response.read(4000000)
    finally:
        conn.close()


def probe(port):
    asset=None
    for locale in ('en','ar'):
        code,kind,body=request(port,'/'+locale)
        check(code==200 and 'text/html' in kind and b'/_next/static/' in body and b'NEXT_HTTP_ERROR_FALLBACK' not in body,
              locale+' page HTTP '+str(code))
        print('PAGE',locale,'HTTP',code,'locale_tag',bool(re.search(
            rb'<html[^>]+lang=["\x27]'+locale.encode()+rb'[-"\x27]',body)),flush=True)
        match=re.search(rb'["\x27](/_next/static/[\w./-]+\.(?:css|js))["\x27?]',body)
        if match and not asset:
            asset=match[1].decode()
    check(asset and '..' not in asset,'no local static asset')
    code,kind,body=request(port,asset)
    check(code==200 and body and ('css' in kind or 'javascript' in kind),'asset response')
    print('STATIC_ASSET_OK',flush=True)
    code,kind,body=request(port,'/api/place-details')
    check(code==400 and 'json' in kind and json.loads(body).get('error')=='Missing place_id','address validation HTTP '+str(code))
    print('ADDRESS_VALIDATION_OK expected_400',flush=True)


def inside(hostns):
    check(os.getuid()!=0 and os.readlink('/proc/self/ns/net')!=hostns,'namespace')
    check([x.split(':')[0].strip() for x in Path('/proc/self/net/dev').read_text().splitlines()[2:]]==['lo'],'interfaces')
    check(os.statvfs('/work/web').f_flag & os.ST_RDONLY,'build mount writable')
    print('PRIVATE_NETWORK_READ_ONLY_BUILD',flush=True)
    port=31791
    env=dict(PATH='/usr/bin:/bin',HOME='/tmp',NODE_ENV='production',NEXT_TELEMETRY_DISABLED='1')
    child=subprocess.Popen(['/node','node_modules/next/dist/bin/next','start','-H','127.0.0.1','-p',str(port)],
                           cwd='/work/web',env=env,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT)
    try:
        for _ in range(120):
            check(child.poll() is None,'private Next exited')
            try:
                with socket.create_connection(('127.0.0.1',port),timeout=1):
                    break
            except OSError:
                time.sleep(.25)
        else:
            raise SystemExit('STOP private server timeout')
        probe(port)
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        print('PRIVATE_NEXT_STOPPED',flush=True)


def main(host,bundle,index,review):
    global phase
    check(socket.gethostname()==host and os.getuid()==0,'host or user')
    os.umask(0o077)
    for path,stem in [(bundle,'act-switch-review-'),(review,'act-review-')]:
        p=Path(path)
        check(re.fullmatch('/var/tmp/'+stem+'[a-z0-9_]{8}',path) and p.resolve(strict=True)==p
              and p.is_dir() and p.stat().st_uid==0 and p.stat().st_mode & 0o077==0,'private path')
    phase='bundle'
    record,manifest=package(Path(bundle),index)
    service_check(record)
    print('BUNDLE_AND_UNIT_FILES_MATCH',flush=True)
    phase='startup'
    kind,calls=startup(show('full-api','ExecStartPre'),Path(record['full-api']['working_directory']))
    print('API_STARTUP_STATIC_ONLY',kind,calls,flush=True)
    phase='website'
    web=Path(review)/'root/work/web'
    check(web.resolve(strict=True)==web and web.is_dir(),'build directory')
    check(read(web/'.next/BUILD_ID').strip(),'no build')
    for name,(_,digest) in manifest.items():
        if name.startswith('web/'):
            check(sha(read(web/name[4:]))==digest,'tracking source drift')
    phase='isolated HTTP'
    with tempfile.TemporaryDirectory(dir='/var/tmp',prefix='act-http-') as temp:
        jail=Path(temp)/'root'
        for path in ('','usr','etc','tmp','run','dev','proc','sys','work','work/web'):
            (jail/path).mkdir()
            (jail/path).chmod(0o1777 if path=='tmp' else 0o755)
        for name in ('bin','sbin','lib','lib64'):
            (jail/name).symlink_to('usr/'+name)
        for name in ('ld.so.cache','hosts','nsswitch.conf'):
            if (Path('/etc')/name).is_file():
                shutil.copyfile(Path('/etc')/name,jail/'etc'/name)
                (jail/'etc'/name).chmod(0o644)
        shutil.copyfile(__file__,jail/'probe.py')
        (jail/'probe.py').chmod(0o644)
        node=Path('/srv/act/website/runtimes/recovery-node24-45c1dfa1aa48/node')
        check(node.resolve(strict=True)==node and node.is_file(),'node')
        shutil.copyfile(node,jail/'node')
        (jail/'node').chmod(0o755)
        props=['RootDirectory='+str(jail),'BindReadOnlyPaths=/usr '+str(web)+':/work/web',
               'User=nobody','Group=nogroup','PrivateNetwork=yes','PrivateDevices=yes',
               'MountAPIVFS=yes','ProtectProc=invisible','NoNewPrivileges=yes','CapabilityBoundingSet=',
               'RestrictNamespaces=yes','RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK',
               'MemoryMax=2G','CPUQuota=125%','TasksMax=200','RuntimeMaxSec=150','LimitCORE=0','Nice=15']
        result=subprocess.run(['/usr/bin/systemd-run','--wait','--pipe','--collect','--quiet']+
                              ['--property='+p for p in props]+['/usr/bin/env','-i','/usr/bin/python3',
                              '-IB','/probe.py','--inside',os.readlink('/proc/self/ns/net')],stdin=subprocess.DEVNULL)
        check(result.returncode==0,'private HTTP checks')
    print('HTTP_CHECKS_PASSED_NO_ACTIVATION')


if __name__=='__main__':
    try:
        if sys.argv[1:2]==['--inside']:
            inside(sys.argv[2])
        else:
            main(*sys.argv[1:])
    except Exception as exc:
        sys.exit('STOP '+phase+' '+type(exc).__name__)
