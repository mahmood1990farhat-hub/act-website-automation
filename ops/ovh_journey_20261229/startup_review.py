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


# Conservative lexical evidence only. No statement is submitted to a database.
SQL_EFFECTS=set("""INSERT DELETE UPDATE ALTER DROP TRUNCATE CREATE GRANT REVOKE
 COPY INTO MERGE DO CALL SET RESET NEXTVAL SETVAL SET_CONFIG VACUUM REFRESH
 EXECUTE LOCK NOTIFY LISTEN COMMIT ROLLBACK BEGIN START PREPARE DISCARD
 PG_ADVISORY_LOCK PG_TRY_ADVISORY_LOCK PG_TERMINATE_BACKEND PG_NOTIFY""".split())
SQL_SAFE=set("""SELECT SHOW CURRENT_DATABASE CURRENT_SCHEMA CURRENT_SCHEMAS CURRENT_USER
 CURRENT_ROLE CURRENT_SETTING SESSION_USER USER HAS_TABLE_PRIVILEGE HAS_DATABASE_PRIVILEGE
 HAS_SCHEMA_PRIVILEGE HAS_SEQUENCE_PRIVILEGE HAS_COLUMN_PRIVILEGE HAS_FUNCTION_PRIVILEGE
 INET_SERVER_ADDR INET_CLIENT_ADDR INET_SERVER_PORT PG_BACKEND_PID PG_HAS_ROLE PG_IS_IN_RECOVERY PG_CATALOG VERSION COUNT EXISTS FROM WHERE AND OR NOT
 IS AS TRUE FALSE NULL COALESCE TO_REGCLASS PG_DATABASE PG_ROLES LIMIT CASE WHEN THEN
 ELSE END IN WITH CAST PG_NAMESPACE POSTGIS_VERSION POSTGIS_FULL_VERSION""".split())
TOKEN=re.compile(r"""(?P<space>\s+)|(?P<comment>--[^\n]*|/\*.*?\*/)|
 (?P<quote>'(?:[^'\\]|'')*')|(?P<identifier>"(?:[^"]|"")*")|
 (?P<word>[a-zA-Z_][a-zA-Z_0-9]*)|(?P<number>\d+)|(?P<param>%s)|
 (?P<symbol>[();.,=<>!:+*/-])""",re.X|re.S)


def evidence(text):
    if text is None:
        return 'dynamic',0,[],[]
    pos=0
    statements=[]
    parts=[]
    quoted=set()
    effects=set()
    while pos<len(text):
        m=TOKEN.match(text,pos)
        if not m or (m.lastgroup=='comment' and m[0].count('/*')>1):
            return 'unsupported',0,[],[]
        pos=m.end()
        token=m[0].upper()
        if m.lastgroup in ('space','comment'):
            continue
        if m.lastgroup=='quote':
            quoted.update(set(re.findall('[A-Z_]+',token)) & SQL_EFFECTS)
            token='?'
        elif m.lastgroup=='word':
            if token in SQL_EFFECTS:
                effects.add(token)
            elif token not in SQL_SAFE:
                token='id'
        elif m.lastgroup=='identifier':
            token='id'
        elif m.lastgroup in ('number','param'):
            token='?'
        if token==';':
            if parts:
                statements.append(parts)
                parts=[]
        else:
            parts.append(token)
    if parts:
        statements.append(parts)
    if not statements:
        return 'empty',0,[],[]
    shape=' ; '.join(' '.join(p) for p in statements)
    return shape[:700],len(statements),sorted(effects),sorted(quoted)


def sql(expr):
    text=literal(expr)
    shape,count,effects,_=evidence(text)
    if not count:
        return 'sql_'+shape
    if effects or count>1:
        return 'sql_mutation_or_multiple'
    if text.strip().rstrip(';').strip().upper()=='SELECT 1':
        return 'sql_select_one'
    if shape.startswith(('SELECT ','SHOW ')):
        return 'sql_query_review' if '(' in shape else 'sql_query'
    return 'sql_other'


def origin(expr):
    if isinstance(expr,ast.Constant):
        return 'constant'
    if isinstance(expr,ast.Attribute):
        return 'attribute'
    if isinstance(expr,ast.Subscript):
        return 'lookup'
    if isinstance(expr,ast.Name):
        return 'variable'
    if isinstance(expr,ast.JoinedStr):
        return 'formatted'
    return 'expression'


def explain(tree,aliases):
    functions={n.name:n.lineno for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
    special=set('setdefault append add extend splitlines endswith joinpath isdir isfile abspath exists resolve '
                'is_absolute is_relative_to fullmatch match search compile format_map keys values items assertTrue '
                'check_output get_connection get_user_model is_valid getLogger info warning error debug '
                'DatabaseWrapper validate_password access is_authenticated read read_text is_symlink stat '
                'isinstance isdigit issubclass Exception AssertionError bool getattr hasattr'.split())
    # Keep local names, arbitrary function names, arguments and literals private.
    calls=Counter()
    for node in ast.walk(tree):
        if not isinstance(node,ast.Call):
            continue
        fn=node.func
        name=getattr(fn,'attr',getattr(fn,'id',''))
        name=aliases.get(name,name)
        if name in ('execute','executemany'):
            shape,n,active,quoted=evidence(literal(node.args[0]) if node.args else None)
            print('SQL_LINE',node.lineno,'statements',n,'outside_literals',active,'in_literals',quoted)
            print('SQL_STRUCTURE',shape)
        if name in ('open','write_text','write_bytes'):
            print('FILE_LINE',node.lineno,'operation',classify(node,aliases),
                  'first_argument',origin(node.args[0] if node.args else None))
        if classify(node,aliases)!='unclassified':
            continue
        if isinstance(fn,ast.Name) and name in functions:
            label='local_function_at_'+str(functions[name])
        elif name in special:
            label='method_'+name
        else:
            label='unresolved_'+type(fn).__name__
        calls[label]+=1
    print('OTHER_CALL_GROUPS',dict(calls))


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


def flow(tree):
    """Show expression provenance using only fixed labels and anonymous IDs."""
    known=BASIC|EFFECT|WRITES|MUTATE|set("""
        os sys pathlib django settings environ environb connection connections
        get_connection execute open check check_settings send_messages
        get_backend ping cache caches get_redis_connection get_client client
        get_connection_params get_host isfile isdir is_symlink readable
        getenv getuid getgid getcwd getpid access path joinpath parent
        argv stdin stdout stderr socket gethostname os_path abspath realpath
        json dumps loads read readlines read_bytes read_text strip splitlines
        append extend keys values items count exists get_connection_class
        DATABASES MEDIA_ROOT STATIC_ROOT BASE_DIR EMAIL_HOST EMAIL_PORT
        EMAIL_BACKEND EMAIL_USE_SSL EMAIL_USE_TLS DEBUG ALLOWED_HOSTS
        CACHES INSTALLED_APPS SECRET_KEY DEFAULT_FROM_EMAIL
        FIREBASE_CREDENTIALS GOOGLE_APPLICATION_CREDENTIALS
        STRIPE_SECRET_KEY STRIPE_PUBLISHABLE_KEY
    """.split())
    names={}
    def label(name):
        if name in known:
            return name
        return names.setdefault(name,'v'+str(len(names)+1))
    def fmt(x):
        if isinstance(x,ast.Name):
            return label(x.id)
        if isinstance(x,ast.Attribute):
            return fmt(x.value)+'.'+label(x.attr)
        if isinstance(x,ast.Constant):
            if isinstance(x.value,str):
                return '<'+scope(x)+'>' if x.value.startswith('/') else '<text>'
            return '<literal>'
        if isinstance(x,ast.Subscript):
            return fmt(x.value)+'[key]'
        if isinstance(x,ast.Call):
            if isinstance(x.func,ast.Attribute) and x.func.attr=='execute':
                return fmt(x.func)+'(SQL)'
            return fmt(x.func)+'('+','.join(fmt(a) for a in x.args)+''.join(
                ',kw='+fmt(k.value) for k in x.keywords)+')'
        if isinstance(x,ast.JoinedStr):
            return 'formatted('+','.join(fmt(v.value) for v in x.values if isinstance(v,ast.FormattedValue))+')'
        if isinstance(x,ast.expr):
            return type(x).__name__+'('+','.join(fmt(c) for c in ast.iter_child_nodes(x)
                if isinstance(c,ast.expr))+')'
        return '?'
    for n in sorted(ast.walk(tree),key=lambda x:getattr(x,'lineno',0)):
        if isinstance(n,ast.Assign):
            desc=','.join(fmt(t) for t in n.targets)+' <- '+fmt(n.value)
        elif isinstance(n,ast.FunctionDef):
            desc='function '+label(n.name)
        elif isinstance(n,(ast.If,ast.Assert)):
            desc='condition '+fmt(n.test)
        elif isinstance(n,ast.Raise):
            desc='raise'
        elif isinstance(n,ast.Return):
            desc='return '+fmt(n.value)
        elif isinstance(n,ast.With):
            desc='with '+','.join(fmt(i.context_expr) for i in n.items)
        elif isinstance(n,ast.Expr):
            desc=fmt(n.value)
        elif isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='write_text':
            target=n.func.value
            if isinstance(target,ast.Call) and target.args and isinstance(target.func,ast.Name) and target.func.id=='Path':
                raw=literal(target.args[0])
                if raw and raw.startswith('/run/') and '..' not in Path(raw).parts:
                    # Report metadata only, never read the payload.
                    import stat
                    p=Path(raw)
                    if p.parent.resolve().is_relative_to('/run'):
                        try:
                            info=p.lstat()
                        except FileNotFoundError:
                            print('RUNTIME_TARGET absent')
                        else:
                            print('RUNTIME_TARGET regular',stat.S_ISREG(info.st_mode),
                                  'symlink',stat.S_ISLNK(info.st_mode),
                                  'group_read',bool(info.st_mode & 0o040),
                                  'other_read',bool(info.st_mode & 0o004))
            continue
        else:
            continue
        print('FLOW',n.lineno,desc[:320])


def inspect_source(src,base):
    tree=ast.parse(src)
    aliases={a.asname:a.name for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)
             for a in n.names if a.asname}
    flow(tree)
    explain(tree,aliases)
    counts=Counter()
    details=[]
    for n in ast.walk(tree):
        if isinstance(n,ast.Call):
            tag=classify(n,aliases)
            counts[tag]+=1
            if not tag.startswith('call_') and tag!='unclassified':
                details.append((n.lineno,tag))
    print('SOURCE_SHA256',hashlib.sha256(src).hexdigest())
    print('RELEASE_LITERAL',base.encode() in src,'MIGRATION_REFERENCE',b'migrat' in src.lower())
    print('CALL_COUNTS',' '.join(k+'='+str(v) for k,v in sorted(counts.items())))
    for line,tag in sorted(details)[:60]:
        print('LINE',line,tag)
    if len(details)>60:
        print('MORE_REVIEW_LINES',len(details)-60)


def main(host,expected=None):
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
    source=path.read_bytes()
    require(not expected or hashlib.sha256(source).hexdigest()==expected,'startup source changed')
    inspect_source(source,base)
    print('STATIC_ONLY_NO_EXECUTION')


if __name__=='__main__':
    try:
        main(*sys.argv[1:])
    except Exception as error:
        sys.exit('STOP '+type(error).__name__)
