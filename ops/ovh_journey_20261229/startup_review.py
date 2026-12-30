"""Read-only pre-start inspection. No import or execution of application code."""
import ast
from collections import Counter
import hashlib
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

COMMANDS={'check','showmigrations','migrate','collectstatic','makemigrations','flush',
          'loaddata','createsuperuser','shell','runserver','diffsettings','inspectdb'}
WRITES={'write','write_text','write_bytes','unlink','remove','mkdir','makedirs','touch',
        'chmod','chown','rename','rmtree','copyfile','copy','move','truncate','symlink_to'}
MUTATE={'save','update','create','delete','bulk_create','bulk_update','insert','commit',
        'update_or_create','get_or_create','set_password','execute_script','executescript','migrate'}
EFFECT={'Popen','run','check_call','call','check_output','exec','system','eval','execv',
        'connect','create_connection','urlopen','send','sendmail','send_message','post','publish',
        'delay','apply_async','send_task','requests','initialize_app','get_wsgi_application',
        'get_asgi_application','setup','import_module','__import__','getattr'}
BASIC={'str','int','float','bool','bytes','len','list','tuple','dict','set','any','all','sorted',
       'sum','max','min','enumerate','zip','range','isinstance','hasattr','type','print','exit',
       'RuntimeError','ValueError','SystemExit','Exception','Path','exists','resolve','is_file','is_dir',
       'stat','is_absolute','access','read_text','read_bytes','getenv','strip','split','join',
       'startswith','endswith','lower','upper','encode','decode','hexdigest','sha256','format',
       'dumps','loads','load','sleep','fetchone','fetchall','fetchmany','close','cursor',
       'check_consistent_history','migration_plan','MigrationExecutor','MigrationLoader',
       'applied_migrations','leaf_nodes','ensure_connection','is_usable','get','filter','count','first'}


def require(ok, msg):
    if not ok:
        raise SystemExit('STOP '+msg)


def literal(expr):
    return expr.value if isinstance(expr,ast.Constant) and isinstance(expr.value,str) else None


def sql(expr):
    text=literal(expr)
    if text is None:
        return 'sql_dynamic'
    q=' '.join(text.strip().rstrip(';').upper().split())
    if q=='SELECT 1':
        return 'sql_select_one'
    if ';' in q or re.search(r'\b(INSERT|DELETE|UPDATE|ALTER|DROP|TRUNCATE|CREATE|GRANT|COPY|INTO|MERGE|DO|CALL|SET|NEXTVAL|SETVAL)\b',q):
        return 'sql_mutation_or_multiple'
    if q.startswith(('SELECT ','SHOW ')):
        return 'sql_query_review' if '(' in q else 'sql_query'
    return 'sql_other'


def scope(expr):
    if isinstance(expr,ast.Call) and isinstance(expr.func,ast.Name) and expr.func.id=='Path' and expr.args:
        expr=expr.args[0]
    name=literal(expr)
    if name is None:
        return 'dynamic'
    for prefix,tag in [('/run/','runtime'),('/tmp/','temp'),('/etc/','config'),('/srv/act/','act_tree'),('/dev/','device')]:
        if name.startswith(prefix):
            return tag
    return 'other_absolute' if name.startswith('/') else 'relative'


def classify(call,aliases):
    attr=isinstance(call.func,ast.Attribute)
    fn=call.func.attr if attr else aliases.get(getattr(call.func,'id',None),getattr(call.func,'id',None))
    obj=call.func.value if attr else None
    args=call.args
    first=args[0] if args else None
    if fn in ('execute','executemany'):
        return sql(first)
    if fn in ('call_command','execute_from_command_line'):
        if fn=='execute_from_command_line' and isinstance(first,(ast.List,ast.Tuple)) and len(first.elts)>1:
            first=first.elts[1]
        cmd=literal(first)
        return 'django_'+(cmd if cmd in COMMANDS else 'other_command')
    if fn=='replace':
        if isinstance(obj,(ast.JoinedStr,)) or literal(obj) is not None:
            return 'string_replace'
        if isinstance(obj,ast.Name) and obj.id in ('os','posix'):
            return 'filesystem_replace'
        return 'replace_unresolved'
    if fn=='open':
        if isinstance(obj,ast.Name) and obj.id=='os':
            return 'os_open_review'
        method=attr and not (isinstance(obj,ast.Name) and obj.id in ('io','builtins'))
        idx=0 if method else 1
        mode=next((kw.value for kw in call.keywords if kw.arg=='mode'),args[idx] if len(args)>idx else ast.Constant('r'))
        value=literal(mode)
        kind='dynamic' if value is None else 'write' if any(c in value for c in 'wax+') else 'read'
        return 'open_'+kind+'_'+scope(obj if method else first)
    if fn=='write' and isinstance(obj,ast.Attribute) and obj.attr in ('stderr','stdout') and isinstance(obj.value,ast.Name) and obj.value.id=='sys':
        return 'console_write'
    if fn in WRITES:
        return 'possible_io_'+fn+'_'+scope(obj if attr and not isinstance(obj,ast.Name) else first)
    if fn in MUTATE:
        return 'possible_mutation_'+fn
    if fn in EFFECT:
        return 'review_'+fn
    if fn in BASIC:
        return 'call_'+fn
    return 'unclassified'


def inspect_source(src,base):
    tree=ast.parse(src)
    aliases={a.asname:a.name for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)
             for a in n.names if a.asname}
    counts=Counter()
    details=[]
    for n in ast.walk(tree):
        if isinstance(n,ast.Call):
            tag=classify(n,aliases)
            counts[tag]+=1
            if not tag.startswith('call_'):
                details.append((n.lineno,tag))
    print('SOURCE_SHA256',hashlib.sha256(src).hexdigest())
    print('RELEASE_LITERAL',base.encode() in src,'MIGRATION_REFERENCE',b'migrat' in src.lower())
    print('CALL_COUNTS',' '.join(k+'='+str(v) for k,v in sorted(counts.items())))
    for line,tag in sorted(details)[:60]:
        print('LINE',line,tag)
    if len(details)>60:
        print('MORE_REVIEW_LINES',len(details)-60)


def main(host):
    require(socket.gethostname()==host and os.getuid()==0,'host or user')
    def prop(key):
        return subprocess.run(['/usr/bin/systemctl','show','act-full-api.service','-p',key,'--value'],
                              capture_output=True,text=True,timeout=15,check=True).stdout.strip()
    cmd=prop('ExecStartPre')
    base=prop('WorkingDirectory')
    require(cmd.count('argv[]=')==1 and base.startswith('/srv/act/backend/releases/'),'unexpected startup shape')
    args=cmd.split('argv[]=',1)[1].split(' ; ignore_errors=',1)[0]
    match=re.search(r'\s([A-Za-z0-9_./-]+\.py)(?:\s|$)',args)
    require(match and not re.search(r'\s-[cm]\s',args),'unexpected invocation')
    path=(Path(base)/match[1]).resolve(strict=True)
    require((path.is_relative_to('/srv/act/backend') or re.match(r'^/etc/act-[^/]+/',str(path)))
            and path.is_file() and path.stat().st_size<=200000,'unexpected script')
    print('HOOK_IN_RELEASE',path.is_relative_to(base),'RELATIVE_INVOCATION',not Path(match[1]).is_absolute())
    inspect_source(path.read_bytes(),base)
    print('STATIC_ONLY_NO_EXECUTION')


if __name__=='__main__':
    try:
        main(*sys.argv[1:])
    except Exception as error:
        sys.exit('STOP '+type(error).__name__)
