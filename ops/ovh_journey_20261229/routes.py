"""Local static route hints only. Never dump service definitions or secret values."""
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
from collections import defaultdict

BACK = ('full-api', 'full-confirm', 'schedule', 'dev-api', 'ovh-api-private')
WEB = ('dev-web','ovh-website-private')
EDGE = ('cf-origin','dev-edge','ovh-nginx-private')


def show(unit, key):
    return subprocess.run(['/usr/bin/systemctl','show','act-'+unit+'.service','-p',key,'--value'],
                          capture_output=True,text=True,check=True,timeout=10).stdout.strip()


def summarize(env, path):
    entries = [s for s in shlex.split(env) if path in s]
    keys = [s.partition('=')[0] for s in entries]
    return dict(pythonpath=keys.count('PYTHONPATH'), other=len(keys)-keys.count('PYTHONPATH'),
                exact_segment=any(path in s.partition('=')[2].split(':') for s in entries))


def endpoints():
    owners = defaultdict(set)
    for unit in BACK+WEB+EDGE:
        cg = show(unit,'ControlGroup')
        if not cg.startswith('/system.slice/act-'):
            continue
        for group in (Path('/sys/fs/cgroup')/cg[1:]).rglob('cgroup.procs'):
            for pid in group.read_text().split():
                for fd in Path('/proc',pid,'fd').glob('*'):
                    try:
                        link = os.readlink(fd)
                    except OSError:
                        continue
                    if link.startswith('socket:['):
                        owners[link[8:-1]].add(unit)
    peers = defaultdict(set)
    for proto in ('tcp','tcp6','unix'):
        for line in Path('/proc/net',proto).read_text().splitlines()[1:]:
            cols = line.split()
            if proto == 'unix':
                if len(cols)!=8 or cols[3]!='00010000':
                    continue
                peers['unix:'+cols[7]].update(owners.get(cols[6],()))
            elif len(cols)>9 and cols[3]=='0A':
                peers[str(int(cols[1].split(':')[1],16))].update(owners.get(cols[9],()))
    return peers


def route_key(value):
    if '$' in value:
        return '?'
    value = re.sub(r'^https?://','',value)
    if value.startswith('unix:'):
        return 'unix:'+value[5:].split(':')[0]
    value = value.split('/')[0]
    match = re.fullmatch(r'(?:localhost|127\.0\.0\.1|\[::1\]):(\d+)',value)
    return match[1] if match else 'group:'+value


def scan(data, peers, base, build):
    data = re.sub(r'(?m)#.*$', '', data)
    groups = defaultdict(set)
    for name, body in re.findall(r'\bupstream\s+(\S+)\s*\{([^{}]*)\}',data):
        for target in re.findall(r'\bserver\s+([^\s;]+)',body):
            groups['group:'+name].update(peers.get(route_key(target)) or ['unknown'])
    print('CONFIG_HINTS','backend_refs',data.count(base),'web_refs',data.count(build),
          'includes',len(re.findall(r'\binclude\s+',data)))
    # Classify locations without disclosing arbitrary route paths or query strings.
    stack = ['other']
    for clause,sep in re.findall(r'([^{};]*)([{};])',data):
        words = clause.split()
        if sep == '{':
            role = stack[-1]
            if words and words[0]=='location':
                uri = words[-1]
                role = next((tag for tag in ('api','ws','_next','static','media','admin')
                             if uri.startswith('/'+tag+'/') or uri=='/'+tag),
                            'root' if uri=='/' else 'other')
                if uri.rstrip('/') in ('/api/places','/api/place-details'):
                    role = uri.rstrip('/').split('/')[-1]
                elif uri in ('/api','/api/'):
                    role = 'api-root'
            stack.append(role)
        elif sep == '}':
            if len(stack)>1:
                stack.pop()
        elif len(words)>1 and words[0] in ('proxy_pass','uwsgi_pass','fastcgi_pass','grpc_pass'):
            k = route_key(words[1])
            print('ROUTE_HINT',stack[-1],','.join(sorted(groups.get(k) or peers.get(k) or ['unknown'])))


def nginx(unit):
    cmd = show(unit,'ExecStart')
    match = re.search(r'(?:^|\s)-c\s+([^\s;]+)',cmd)
    if not match:
        return None
    p = Path(match[1])
    if not p.is_absolute():
        prefix = re.search(r'(?:^|\s)-p\s+([^\s;]+)',cmd)
        if not prefix:
            return None
        p = Path(prefix[1])/p
    p = p.resolve(strict=True)
    if not any(p.is_relative_to(root) for root in ('/etc','/run','/srv/act')) or not p.is_file() or p.stat().st_size>2000000:
        return None
    return p.read_text(errors='replace')


def preview(unit, old, new, env):
    # Render in memory only. No daemon operations and no .conf output.
    if not re.fullmatch(r'/[a-zA-Z0-9_./-]+',new):
        raise ValueError('unsafe path')
    result = '[Service]\nWorkingDirectory='+new+'\n'
    entries = shlex.split(env)
    if unit in BACK:
        values = [s.partition('=')[2] for s in entries if s.startswith('PYTHONPATH=')]
        if len(values)!=1 or any(old in s and not s.startswith('PYTHONPATH=') for s in entries):
            raise ValueError('environment drift')
        parts = values[0].split(':')
        if parts.count(old)!=1 or values[0].count(old)!=1 or not all(
                re.fullmatch(r'/[a-zA-Z0-9_./-]+',x) for x in parts):
            raise ValueError('path drift')
        parts[parts.index(old)] = new
        result += 'Environment="PYTHONPATH='+':'.join(parts)+'"\n'
    elif unit not in WEB or any(old in x for x in entries):
        raise ValueError('unexpected unit')
    return result


def startup(pre):
    if not pre:
        return 'none'
    names = re.findall(r'path=([^ ;}]+)',pre)
    known = {'mkdir','install','chown','chmod','rm','test','true','sleep','ln',
             'bash','sh','python','python3','node','env','systemd-tmpfiles','cp','touch'}
    return ','.join(Path(n).name if Path(n).name in known else 'custom' for n in names) or 'other'


def plan(host):
    if socket.gethostname()!=host or os.geteuid()!=0:
        raise SystemExit('STOP host or user')
    targets = ('full-api','full-confirm','schedule','dev-web')
    for unit in targets:
        old = show(unit,'WorkingDirectory')
        parent = '/srv/act/backend/releases/' if unit in BACK else '/srv/act/website/build-'
        if not old.startswith(parent):
            raise SystemExit('STOP changed layout')
        env = show(unit,'Environment')
        snippet = preview(unit,old,parent+'PREVIEW_ONLY',env)
        pre = show(unit,'ExecStartPre')
        print('PROPOSED',unit,'directives',len(snippet.splitlines())-1,'startup',startup(pre),
              'environment_files',bool(show(unit,'EnvironmentFiles')),
              'override_collision', 'zz-act-journey' in show(unit,'DropInPaths'),
              'path_in_command',any(old in show(unit,k) for k in ('ExecStart','ExecStartPre','ExecStop')))
    data = nginx('cf-origin')
    if not data:
        raise SystemExit('STOP origin unavailable')
    scan(data,endpoints(),show('full-api','WorkingDirectory'),show('dev-web','WorkingDirectory'))
    build = Path(show('dev-web','WorkingDirectory'))
    for name in ('places','place-details'):
        print('HANDLER',name,'source',(build/'src/app/api'/name/'route.ts').is_file(),
              'compiled',(build/'.next/server/app/api'/name/'route.js').is_file())
    print('PLAN_ONLY_NO_ACTIVATION')


def main(host):
    if socket.gethostname()!=host or os.geteuid()!=0:
        raise SystemExit('STOP host or user')
    base = show('full-api','WorkingDirectory')
    build = show('dev-web','WorkingDirectory')
    if not base.startswith('/srv/act/backend/releases/') or not build.startswith('/srv/act/website/build-'):
        raise SystemExit('STOP layout')
    for unit in BACK+WEB:
        path = base if unit in BACK else build
        pre = show(unit,'ExecStartPre')
        kinds = [x for x in ['migrate','collectstatic','celery','manage.py','npm','build'] if x in pre]
        print('UNIT',unit,'same_dir',show(unit,'WorkingDirectory')==path,
              'env',summarize(show(unit,'Environment'),path),
              'pre',kinds or ('unclassified' if pre else 'none'),
              'reload_needed',show(unit,'NeedDaemonReload'))
    peers = endpoints()
    for port in ('443','8443'):
        print('LISTENER',port,sorted(peers.get(port,())) or ['unknown'])
    for unit in EDGE:
        print('PROXY',unit)
        try:
            data = nginx(unit)
            if data:
                scan(data,peers,base,build)
            else:
                print('UNRESOLVED_CONFIG')
        except Exception as exc:
            print('UNRESOLVED_CONFIG',type(exc).__name__)
    print('READ_ONLY_ROUTE_HINTS_COMPLETE')


if __name__ == '__main__':
    try:
        if sys.argv[1:2] == ['--plan']:
            plan(*sys.argv[2:])
        else:
            main(*sys.argv[1:])
    except Exception as exc:
        sys.exit('STOP '+type(exc).__name__)
