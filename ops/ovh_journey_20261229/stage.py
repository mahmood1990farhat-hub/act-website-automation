"""Debian 12 staging only. Use trusted local source trees. Never activate a release."""
from pathlib import Path
import hashlib, json, os, re, shutil, socket, subprocess, sys, tempfile, urllib.request

PINS = {
    'backend': 'b08ad81745ab4646210c906341e0727dadb830cd/act_backend-main/',
    'web': '4d0c0b7b50cfcda9dc345ce46244df263484497e/act_website-main/',
}
TESTS = {
    "backend/apps/trips/tests/test_journey_report.py": "e6424389b9edb7211f254a01040941ce8eedf8ab369d2caa6256cb3f08e03054",
    "backend/apps/trips/tests/test_tracking_access.py": "c7c4fe3fcd905a9068630c2bb27e9731614b2d1244f20ed620f9a0cd29af3ebd",
    "backend/apps/trips/tests/journey_report_test_urls.py": "a1d76779dce4921e84432d3977f8723c48cbc4f6680f8916ffa28cb0613b4763",
    "backend/myProject/settings/journey_report_tests.py": "dd8af6d69c2801da15fee60b764dc7c106b8066377045caca2f7c17f4af70ece",
    "backend/myProject/settings/tracking_tests.py": "e2cf3bd66a7bb92e004d58b50fc7e80fe5dc38d306a19a48ab12aed0d7dfe1ce",
    "web/tests/tracking-environment/url.test.mjs": "58cdc925c46802bbbc504205016c5529d66ac1b7e2ff457e1c91e21a500d4a59",
    "web/tests/tracking-environment/effects.cjs": "028e03d1d51cc16c99323a14c018dca431278f4e64e6a0031a802a4a220c211f"
}
OPS = '5189941e98555a21b5bfa5e0c057a3c0d6068e46/ops/ovh_journey_20261229/'
RAW = 'https://raw.githubusercontent.com/mahmood1990farhat-hub/act-website-automation/'
ARCHIVE = '174b8eed31b1fc72a31ea7d3fce90f25a5c97c820b3e91ffcc75ff7898f914e4'
phase = 'inputs'


def require(ok, detail):
    if not ok:
        raise SystemExit('STOP ' + detail)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fetch(path, sha):
    with urllib.request.urlopen(RAW + path, timeout=35) as r:
        data = r.read(2000000)
    require(digest(data) == sha, 'download mismatch ' + path)
    return data


def candidate(base, web, out, backend_only=False):
    code = fetch(OPS+'prepare.py', '66f2fb63f82eacbbc28921e7c256aeafc01fcc547d403a8102ec1ef6a650a6af')
    manifest = fetch(OPS+'files.json', '2fbc7c3f6063fefe9c26f22962299ce8f42a376666ce85e03b8b6dcd0680efae')
    (out/'files.json').write_bytes(manifest)
    namespace = {'__file__': str(out/'prepare.py'), '__name__': 'offline'}
    exec(compile(code, 'prepare.py', 'exec'), namespace)
    files = json.loads(manifest)
    if backend_only:
        files = {k:v for k,v in files.items() if k.startswith('backend/')}
        require(len(files) == 12, 'backend manifest')
        for k, (before, _) in files.items():
            namespace['read_file'](base, Path(k).relative_to('backend'), before)
    for name, (_, sha) in files.items():
        area, path = name.split('/', 1)
        dest = out/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(fetch(PINS[area]+path, sha))
    if backend_only:
        print('BACKEND_BASELINE_AND_CANDIDATE_OK files=12',flush=True)
        return files
    archive = out/'journey.tar'
    namespace['prepare'](base, web, out/'backend', out/'web', archive)
    require(digest(archive.read_bytes()) == ARCHIVE, 'archive mismatch')
    print('BASELINE_AND_CANDIDATE_OK files=14', flush=True)
    return files


def dependency_root(web, allowed):
    root = (web/'node_modules').resolve(strict=True)
    require(root.is_relative_to(allowed) and root != allowed and root.is_dir()
            and not web.is_relative_to(root), 'dependency location outside approved website tree')
    for pkg, version in [('next','16.5.2'),('react','19.3.1'),('react-dom','19.3.1'),('typescript','5.8.3')]:
        manifest = root/pkg/'package.json'
        require(manifest.resolve(strict=True) == manifest and
                json.loads(manifest.read_bytes())['version'] == version, 'dependency drift '+pkg)
    cli = root/'next/dist/bin/next'
    require(cli.resolve(strict=True) == cli and cli.is_file(), 'Next CLI unavailable')
    return root


def copy_sources(base, target, backend, modules=None):
    skip = {'.git','.venv','venv','__pycache__','.next','.cache','media','private_driver_documents',
            'logs','staticfiles','coverage','.ssh','.aws','.npmrc','.netrc','credentials','secrets'}
    # Only the separately validated dependency root can be linked. Recreate local
    # links only when the destination already exists in the fresh copy.
    area = 'backend' if backend else 'web'
    links = []
    excluded = []
    def ignore(folder, names):
        folder = Path(folder)
        if modules is not None and folder.is_relative_to(modules):
            rel = Path('node_modules')/folder.relative_to(modules)
        else:
            rel = folder.relative_to(base)
        omit = set()
        for name in names:
            path = Path(folder)/name
            if modules is not None and folder == base and name == 'node_modules':
                omit.add(name)
            elif (name in skip or name.startswith('.env') or name.endswith(('.pem','.key','.p12','.pfx','.sqlite3','.log','.dump','.sql','.pyc'))
                    or 'firebase-adminsdk' in name.lower() or 'service-account' in name.lower()):
                omit.add(name)
            elif path.is_symlink():
                omit.add(name)
                if not backend and rel.parts[:1] == ('node_modules',):
                    links.append((rel/name, path.readlink()))
                else:
                    excluded.append(('source', rel/name))
            elif not path.is_dir() and not path.is_file():
                omit.add(name)
                excluded.append(('special', rel/name))
            elif backend and not path.is_dir() and path.suffix != '.py':
                omit.add(name)
        return omit
    shutil.copytree(base, target, symlinks=True, ignore=ignore, copy_function=shutil.copy)
    deps = target/'node_modules'
    if modules is not None:
        shutil.copytree(modules, deps, symlinks=True, ignore=ignore, copy_function=shutil.copy)
    restored = 0
    for rel, raw in links:
        # Reject traversal above the dependency root even if it comes back.
        if raw.is_absolute():
            origin = modules if modules is not None and raw.is_relative_to(modules) else base/'node_modules'
            if not raw.is_relative_to(origin):
                excluded.append(('external', rel))
                continue
            parts = []
            tokens = raw.relative_to(origin).parts
        else:
            parts = list(rel.parent.parts[1:])
            tokens = raw.parts
        for part in tokens:
            if part == '..':
                if not parts:
                    break
                parts.pop()
            else:
                parts.append(part)
        else:
            dest = deps.joinpath(*parts)
            if parts and dest.is_file() and not dest.is_symlink():
                (target/rel).symlink_to(os.path.relpath(dest, (target/rel).parent))
                restored += 1
                continue
        excluded.append(('unavailable', rel))
    print('COPY',area,'internal_links',restored,'omitted',len(excluded),flush=True)
    if excluded:
        for reason, rel in excluded[:6]:
            print('OMITTED',area,reason,digest(str(rel).encode())[:12],flush=True)
    return len(excluded)


def overlay(out, work, files, fetcher=fetch, backend_only=False):
    for name in list(files) + list(TESTS):
        area, path = name.split('/', 1)
        if backend_only and area != 'backend':
            continue
        dest = work/name
        if name in files:
            before, after = files[name]
            require((digest(dest.read_bytes()) if dest.exists() else None) == before, 'copy mismatch '+name)
            data = (out/name).read_bytes()
        else:
            after = TESTS[name]
            data = fetcher(PINS[area]+path, after)
        require(digest(data) == after, 'staging hash '+name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


def verify_network(host_namespace):
    require(os.readlink('/proc/self/ns/net') != host_namespace, 'host network namespace')
    rows = Path('/proc/self/net/dev').read_text().splitlines()[2:]
    require([row.partition(':')[0].strip() for row in rows] == ['lo'], 'network isolation')
    print('PRIVATE_LOOPBACK_VERIFIED',flush=True)


def stage_python(venv, target, version='3.11'):
    # Trusted installed packages only. Never execute the source interpreter
    # as root or grant the sandbox membership in any live service group.
    site = Path('lib') / ('python'+version) / 'site-packages'
    packages = (venv/site).resolve(strict=True)
    require(packages.is_relative_to(venv) and packages != venv, 'package location')
    require((packages/'django/__init__.py').is_file(), 'Django package missing')
    target.mkdir()
    omitted = []
    def exclude(folder, names):
        skip = set()
        for name in names:
            path = Path(folder)/name
            if name == '__pycache__' or name.startswith('.env') or name.endswith(('.pyc','.key','.p12','.pfx')):
                skip.add(name)
            elif path.is_symlink() or not (path.is_dir() or path.is_file()):
                omitted.append(name)
                skip.add(name)
        return skip
    shutil.copytree(packages,target/site,ignore=exclude,copy_function=shutil.copy,symlinks=True)
    (target/'bin').mkdir()
    (target/'pyvenv.cfg').write_text('home = /usr/bin\ninclude-system-site-packages = false\n')
    for path in [target,*target.rglob('*')]:
        require(not path.is_symlink(), 'unexpected package link')
        path.chmod(0o755 if path.is_dir() or path.stat().st_mode & 0o111 else 0o644)
    (target/'bin/python').symlink_to('/usr/bin/python'+version)
    print('PRIVATE_PYTHON_COPY omitted',len(omitted),flush=True)
    return len(omitted)


# Debian routes these GDAL dependencies through /etc/alternatives. Only
# reconstruct the two validated library links, never mount the host's /etc.
MATH_LIBS = ('libblas.so.3', 'liblapack.so.3')


def missing_sonames(data):
    return sorted(set(re.findall(
        r'\b(lib[A-Za-z0-9_+.-]{1,80}\.so(?:\.\d+)*): cannot open shared object file: No such file or directory',
        data)))


PG_EXT = Path('/usr/share/postgresql/15/extension')


def classify_control_error(data):
    if ('NotSupportedError' in data and 'extension "postgis" is not available' in data
            and 'could not open extension control file' in data.lower()
            and str(PG_EXT/'postgis.control') in data and 'No such file or directory' in data):
        return 'missing_postgis_control'
    if 'could not open extension control file' in data.lower():
        return 'other_control_error'
    return 'unconfirmed'


def verify_pair(work):
    results = []
    for label in ('baseline','journey'):
        log = work/(label+'.log')
        require(log.resolve(strict=True) == log and log.is_file()
                and log.stat().st_size < 2000000, 'previous log unavailable '+label)
        result = classify_control_error(log.read_text(errors='replace'))
        print('PREVIOUS', label, result, flush=True)
        results.append(result)
    require(results == ['missing_postgis_control']*2, 'different database failure, no retry')


def postgis_link(ext=PG_EXT, alternatives=Path('/etc/alternatives')):
    entry = ext/'postgis.control'
    require(entry.is_symlink(), 'PostGIS control link not found')
    via = Path(os.path.abspath(entry.parent/entry.readlink()))
    require(via.parent == alternatives and re.fullmatch(r'[A-Za-z0-9_.+-]+',via.name)
            and 'postgis' in via.name and via.is_symlink(), 'unexpected PostGIS link')
    target = via.resolve(strict=True)
    require(target == ext/'postgis-3.control' and target.is_file(), 'unexpected PostGIS target')
    return via.name, target


def install_control(jail, link):
    name, target = link
    (jail/'etc/alternatives'/name).symlink_to(target)
    print('STAGED_POSTGIS_CONTROL',flush=True)


# No persistent database change. Run after network isolation and private initdb.
PROBE = """BEGIN;
DO $$ BEGIN
    IF current_setting('data_directory') <> '/work/db'
       OR current_database() <> 'act_tracking_test' THEN
        RAISE EXCEPTION 'unexpected database';
    END IF;
END $$;
CREATE EXTENSION postgis;
SELECT postgis_lib_version(), ST_AsText(ST_MakePoint(0,0));
ROLLBACK;"""


def check_previous(review):
    require(re.fullmatch(r'/var/tmp/act-review-[a-z0-9_]{8}',str(review))
            and review.resolve(strict=True) == review and review.stat().st_uid == 0
            and review.stat().st_mode & 0o077 == 0, 'invalid review directory')
    work = review/'root/work'
    if (work/'baseline.log').exists() or (work/'journey.log').exists():
        verify_pair(work)
        return 'postgis'
    log = work/'python_imports.log'
    require(log.resolve(strict=True) == log and log.is_file()
            and log.stat().st_size < 512000, 'previous preflight log unavailable')
    data = log.read_text(errors='replace')
    missing = missing_sonames(data)
    print('PREVIOUS_MISSING_LIBRARY', missing or 'unidentified', flush=True)
    require(len(missing)==1 and missing[0] in MATH_LIBS, 'different import failure, no retry')
    return missing[0]


def stage_math_links(jail, usr_lib=Path('/usr/lib'), alternatives=Path('/etc/alternatives')):
    import sysconfig
    arch = sysconfig.get_config_var('MULTIARCH')
    require(arch and re.fullmatch(r'[a-zA-Z0-9_-]+',arch), 'unknown architecture')
    output = jail/'etc/alternatives'
    output.mkdir()
    output.chmod(0o755)
    installed = []
    for name in MATH_LIBS:
        entry = usr_lib/arch/name
        link = alternatives/(name+'-'+arch)
        if not entry.is_symlink() or entry.readlink() != link:
            continue
        resolved = link.resolve(strict=True)
        require(resolved.is_relative_to(usr_lib/arch) and resolved.is_file(),
                'unexpected system library location')
        (output/link.name).symlink_to(resolved)
        installed.append(name)
    print('STAGED_LIBRARY_LINKS',installed,flush=True)
    return installed


# Only for the fresh, isolated database created by this script.
GUARD = """
import django
django.setup()
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from apps.trips.models import Trip
from apps.earnings.models import DriverEarningLedger
from decimal import Decimal
with connection.cursor() as c:
    c.execute("SELECT current_database(), current_setting('data_directory')")
    assert c.fetchone() == ('act_tracking_test','/work/db')
applied = MigrationRecorder(connection).applied_migrations()
assert ('trips','0009_journey_timestamps') in applied
"""

SEED = """
assert ('trips','0010_pickup_approach') not in applied
from apps.trips.tests.test_journey_report import JourneyReportTests
from datetime import timedelta
assert not Trip.objects.exists()
case = JourneyReportTests()
case.setUp()
try:
    case.set_trip(status='completed', started_at=case.started,
                  completed_at=case.started+timedelta(seconds=302,microseconds=554932))
    case.add_earning()
finally:
    case.doCleanups()
"""

READ = """
assert ('trips','0010_pickup_approach') in applied
trip = Trip.objects.get()
assert trip.is_paid and trip.status=='completed' and trip.cost==Decimal('80.00')
assert int((trip.completed_at-trip.started_at).total_seconds())==302
ledger = DriverEarningLedger.objects.get(trip=trip)
assert ledger.driver_id==trip.base_driver_id and ledger.net_amount==Decimal('64.00')
"""

PRIVACY = """
from apps.trips.tests.test_journey_report import JourneyReportTests
from apps.trips.serializers.trip import TripWithStopPointSerializer
from apps.trips.views.driver_trips import DriverTripsListView
from apps.trips.models.trip import PickupApproach
from django.conf import settings
from django.urls import path, clear_url_caches
from importlib import import_module
assert not PickupApproach.objects.exists()
case = JourneyReportTests()
case.client = case.client_for(trip.base_driver.user)
case.detail_url = f'/api/driver/trips/{trip.pk}/'
response, report = case.get_report()
assert report['actual_duration_seconds']==302
assert report['driver_earnings']['amount']=='64.00'
import_module(settings.ROOT_URLCONF).urlpatterns.append(path('api/driver/trips/',DriverTripsListView.as_view()))
clear_url_caches()
listing = case.client.get('/api/driver/trips/?status=completed')
assert listing.status_code==200
rows = listing.data['data']['trips']
assert len(rows)==1 and rows[0]['id']==trip.pk
def private(value):
    if isinstance(value,dict):
        for key,item in value.items():
            assert not any(k in key.lower() for k in ('commission','fare','cost','gross','payment_intent'))
            private(item)
    elif isinstance(value,(list,tuple)):
        for item in value:
            private(item)
    elif isinstance(value,str):
        assert value not in ('80.00','16.00')
for item in [rows[0],response.data['data']]:
    assert item['driver_earnings']=='64.00'
    private(item)
for role in ['passenger','admin']:
    data = TripWithStopPointSerializer(trip,context={'account_type':role}).data
    assert data['cost']=='80.00' and not data.get('driver_earnings')
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
staff = case.user('staff-check','passenger')
staff.is_staff = True
staff.save(update_fields=['is_staff'])
refresh = str(RefreshToken.for_user(staff))
def renew():
    return APIClient().post('/api/auth/token/refresh/',{'refresh_token':refresh},format='json')
renewed = renew()
assert renewed.status_code==200
token = RefreshToken(renewed.data['refresh_token'])
assert token.get('act_driver_app') is None
assert token['exp']-token['iat']==int(RefreshToken.lifetime.total_seconds())
assert renew().status_code in (401,403)
PickupApproach.objects.create(trip=trip)
"""

ROLLBACK = """
from django.db import transaction
with transaction.atomic():
    assert Trip.objects.filter(pk=trip.pk).update(distance_miles=16)==1
    assert Trip.objects.get(pk=trip.pk).distance_miles==16
    transaction.set_rollback(True)
assert Trip.objects.get(pk=trip.pk).distance_miles==trip.distance_miles
"""

RESUME = """
from apps.trips.models.trip import PickupApproach
assert PickupApproach.objects.get(trip=trip).delivery_status=='held'
assert trip.distance_miles==15.5
"""


def rehearse(run,py):
    old, new = '/work/previous','/work/backend'
    steps = [
        ('previous_schema',['manage.py','migrate','--noinput','--skip-checks'],old),
        ('seed_before_upgrade',['-c',GUARD+SEED],new),
        ('upgrade_with_data',['manage.py','migrate','trips','0010','--noinput'],new),
        ('role_projections',['-c',GUARD+READ+PRIVACY],new),
        ('old_code_read_write',['-c',GUARD+READ+ROLLBACK],old),
        ('candidate_resume',['-c',GUARD+READ+RESUME],new)]
    for label, args, cwd in steps:
        if not run(label,[py,'-B',*args],cwd):
            return False
    return True


def inside(py, host_namespace, backend_only=False, compatibility=False):
    global phase
    phase = 'sandbox checks'
    # All paths below are within the disconnected temporary root.
    require(os.geteuid() != 0 and Path('/work/.isolated').is_file(), 'isolation')
    verify_network(host_namespace)
    require(not Path('/run/postgresql').exists(), 'run')
    pg = '/usr/lib/postgresql/15/bin/'
    env = dict(PATH='/tools:/usr/bin:/bin:'+pg, HOME='/work', LANG='C.UTF-8', LC_ALL='C.UTF-8',
               PYTHONDONTWRITEBYTECODE='1', NEXT_TELEMETRY_DISABLED='1', CI='1',
               DJANGO_SETTINGS_MODULE='myProject.settings.journey_report_tests',
               ACT_TRACKING_ACCESS_TESTS='1', SECRET_KEY=os.urandom(32).hex(), DEBUG='False',
               DB_NAME='act_tracking_test', DB_USER='act', DB_HOST='127.0.0.1', DB_PORT='5432',
               DB_PASSWORD='isolated', TWILIO_ACCOUNT_SID='AC'+'0'*32,
               TWILIO_VERIFY_SERVICE_SID='VA'+'0'*32, TWILIO_AUTH_TOKEN='isolated',
               GOOGLE_MAPS_API_KEY='isolated', STRIPE_SECRET_KEY='sk_test_isolated',
               STRIPE_WEBHOOK_SECRET='whsec_isolated', FIREBASE_CREDENTIALS_PATH='tests/missing.json',
               REDIS_URL='redis://127.0.0.1:1/0', CELERY_BROKER_URL='memory://', EMAIL_HOST='localhost',
               EMAIL_PORT='1', EMAIL_USE_TLS='False', EMAIL_HOST_USER='ci@example.invalid',
               EMAIL_HOST_PASSWORD='isolated', ADMIN_EMAIL='admin@example.invalid',
               APP_BASE_URL='https://api.example.invalid', ACT_PUBLIC_WEBSITE_URL='https://website.example.invalid',
               ACT_EMAIL_ASSETS_BASE_URL='https://api.example.invalid/static/email-assets', N8N_ENABLED='False')
    failures = []

    def run(label, args, cwd='/work/backend'):
        print('RUN', label, flush=True)
        if not os.access(args[0],os.X_OK):
            print('FAIL',label,'runtime unavailable',flush=True)
            failures.append(label)
            return False
        with open('/work/'+label+'.log','w') as log:
            result = subprocess.run(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)
        data = Path('/work/'+label+'.log').read_text(errors='replace')
        if label == 'journey' and not re.search(r'Ran 44 tests\b',data):
            failures.append('journey_count')
            print('UNEXPECTED_TEST_COUNT',re.findall(r'Ran [0-9]+ tests',data),flush=True)
        if result.returncode:
            for soname in missing_sonames(data)[:5]:
                print('MISSING_LIBRARY',soname,flush=True)
            for token in ('could not open extension control file','could not load library',
                          'could not access file','already exists','does not exist','undefined symbol',
                          'could not open file','extension "postgis" is not available'):
                if token in data.lower():
                    print('DATABASE_DIAGNOSTIC',label,token,flush=True)
            markers = ('permission denied','no such file','cannot find module','module not found',
                       'failed to fetch','getaddrinfo','network is unreachable','type error',
                       'connection refused','not available','could not open','out of memory')
            for module in sorted(set(re.findall(r"No module named '([a-zA-Z0-9_.]+)'",data)))[:5]:
                print('MISSING_IMPORT',module,flush=True)
            for category in ('ImproperlyConfigured','PermissionError','ModuleNotFoundError','OperationalError',
                             'UndefinedTable','InconsistentMigrationHistory','GDALException','AssertionError',
                             'ImportError','SyntaxError','AttributeError','FieldError','SystemCheckError'):
                if category in data:
                    print('ERROR_TYPE',category,flush=True)
            print('DIAGNOSTICS',label,[k for k in markers if k in data.lower()],flush=True)
            failures.append(label)
            print('FAIL', label, sorted(set(re.findall(r'\b[A-Za-z]+(?:Error|Exception)\b', data)))[:6], flush=True)
            return False
        print('PASS',label, re.findall(r'Ran [0-9]+ tests',data),flush=True)
        return True

    phase = 'isolated tests'
    native = ("import ctypes, ctypes.util; "
              "names = [ctypes.util.find_library(n) for n in ('gdal','geos_c')]; "
              "assert all(names); [ctypes.CDLL(n) for n in names]")
    require(run('gis_libraries',[py,'-IB','-c',native]),'GIS library preflight')
    check = ("import sys, django; "
             "assert sys.version_info[:2]==(3,11) and sys.prefix=='/runtime'; "
             "assert django.__file__.startswith('/runtime/') and django.get_version()=='4.2.30'; "
             "import rest_framework, channels; from django.contrib.gis import gdal, geos")
    require(run('python_imports',[py,'-IB','-c',check]),'private Python preflight')
    if not backend_only:
        run('node_version',['/node','-e','if(process.version!=="v24.24.0")process.exit(1)'])
    manage = [py, 'manage.py']
    if run('initdb',[pg+'initdb','-D','/work/db','-U','act','-A','trust','--no-locale','-E','UTF8']) and run(
        'postgres',[pg+'pg_ctl','-D','/work/db','-l','/work/postgres-server.log','-o','-k /tmp -h 127.0.0.1 -p 5432','-w','start']):
        try:
            if run('createdb',[pg+'createdb','-h','127.0.0.1','-U','act','act_tracking_test']):
                require(run('postgis_probe',[pg+'psql','-X','-w','-h','127.0.0.1','-U','act',
                    '-d','act_tracking_test','-v','ON_ERROR_STOP=1','-c',PROBE]),'PostGIS probe failed')
                if compatibility:
                    require(rehearse(run,py),'compatibility rehearsal failed')
                else:
                    run('django',manage+['check'])
                    run('models',manage+['makemigrations','trips','--check','--dry-run'])
                    if run('baseline',manage+['migrate','trips','0009','--noinput']) and run('plan',manage+['migrate','trips','0010','--plan']):
                        plan = Path('/work/plan.log').read_text()
                        if re.findall(r'^\w+\.\d+\w*', plan, re.M) == ['trips.0010_pickup_approach']:
                            run('migration',manage+['migrate','trips','0010','--noinput'])
                        else:
                            failures.append('unexpected_plan')
                    run('journey',manage+['test','apps.trips.tests.test_journey_report','apps.trips.tests.test_tracking_access','--noinput'])
        finally:
            run('stopdb',[pg+'pg_ctl','-D','/work/db','-m','fast','-w','stop'])
    if backend_only:
        require(not failures, ','.join(failures))
        print('COMPATIBILITY_REHEARSAL_PASSED' if compatibility else 'ISOLATED_BACKEND_CHECKS_PASSED', flush=True)
        return
    for label, args in [('urls',['--test','tests/tracking-environment/url.test.mjs']),
                        ('effects',['tests/tracking-environment/effects.cjs']),
                        ('build',['node_modules/next/dist/bin/next','build'])]:
        run(label,['/node']+args,'/work/web')
    if not Path('/work/web/.next/BUILD_ID').is_file():
        failures.append('build_id')
    require(not failures, ','.join(failures))
    print('ISOLATED_CHECKS_PASSED', flush=True)


def main():
    global phase
    os.umask(0o077)
    retry = sys.argv[1:2] == ['--postgis-retry']
    compatibility = sys.argv[1:2] == ['--compatibility']
    backend_only = compatibility or retry or sys.argv[1:2] == ['--backend-only']
    if backend_only:
        _, host, b, runtime = sys.argv[1:5]
        require(len(sys.argv) in (5,6), 'arguments')
        web = node = None
    else:
        host, b, w, runtime, executable = sys.argv[1:]
        web, node = Path(w), Path(executable)
    require(os.getuid() == 0 and host == socket.gethostname(), 'host or account')
    previous = check_previous(Path(sys.argv[5])) if backend_only and len(sys.argv)==6 else None
    require(not retry or previous == 'postgis', 'previous PostGIS failure required')
    control = None
    if previous == 'postgis' or (PG_EXT/'postgis.control').is_symlink():
        control = postgis_link()
        print('POSTGIS_CONTROL_TARGET_VERIFIED',flush=True)
    base, venv = Path(b), Path(runtime)
    for p in filter(None,(base,web,venv,node)):
        require(p.resolve(strict=True) == p and str(p).startswith('/srv/act/') and re.fullmatch(r'[a-zA-Z0-9/_.-]+',str(p)), 'paths')
    require(shutil.disk_usage('/var/tmp').free > 12*1024**3, 'space')
    require(not list((base/'apps/trips/migrations').glob('00[1-9][0-9]*.py')), 'migration drift')
    if not backend_only:
        for name, pin in [('package.json','7046f06e624c'),('package-lock.json','0890381eaa4f'),('next.config.ts','f46be3441e83')]:
            data = (web/name).read_bytes()
            require(hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest().startswith(pin),'website drift')
        modules = dependency_root(web, Path('/srv/act/website'))
        print('DEPENDENCIES_VERIFIED',flush=True)
    out = Path(tempfile.mkdtemp(prefix='act-review-',dir='/var/tmp'))
    print('PRIVATE_REVIEW',out,flush=True)
    phase = 'download and verify'
    files = candidate(base,web,out,backend_only)
    phase = 'isolated copy'
    jail = out/'root'
    jail.mkdir(mode=0o755)
    jail.chmod(0o755)
    work = jail/'work'
    work.mkdir()
    phase = 'backend copy'
    omitted = copy_sources(base,work/'backend',True)
    if compatibility:
        require(not omitted,'incomplete previous copy')
        shutil.copytree(work/'backend',work/'previous')
    if not backend_only:
        phase = 'website copy'
        omitted += copy_sources(web,work/'web',False,modules)
        dependency_root(work/'web',work/'web')
        print('DEPENDENCY_COPY_VERIFIED',flush=True)
    phase = 'test files and overlay'
    overlay(out,work,files,backend_only=backend_only)
    if compatibility:
        for name in ('tracking_tests.py','journey_report_tests.py'):
            rel = Path('myProject/settings')/name
            shutil.copyfile(work/'backend'/rel,work/'previous'/rel)
    (work/'.isolated').touch()
    for name in ('tmp','run','etc','usr','dev','proc','sys'):
        (jail/name).mkdir()
        (jail/name).chmod(0o1777 if name=='tmp' else 0o755)
    for name in ('bin','sbin','lib','lib64'):
        (jail/name).symlink_to('usr/'+name)
    for name in ('ld.so.cache','nsswitch.conf','hosts','localtime','services'):
        src = Path('/etc')/name
        if src.is_file():
            shutil.copyfile(src,jail/'etc'/name)
            (jail/'etc'/name).chmod(0o644)
    phase = 'native libraries'
    installed = stage_math_links(jail)
    require(previous in (None,'postgis') or previous in installed, 'missing library link not resolved')
    if control:
        install_control(jail,control)
    (jail/'etc/passwd').write_text('nobody:x:65534:65534:nobody:/work:/usr/sbin/nologin\n')
    (jail/'etc/group').write_text('nogroup:x:65534:\n')
    for name in ('passwd','group'):
        (jail/'etc'/name).chmod(0o644)
    if not backend_only:
        shutil.copyfile(node,jail/'node')
        (jail/'node').chmod(0o755)
        (jail/'tools').mkdir()
        (jail/'tools').chmod(0o755)
        (jail/'tools/node').symlink_to('../node')
    shutil.copyfile(__file__,jail/'stage.py')
    (jail/'stage.py').chmod(0o644)
    phase = 'private runtime copy'
    omitted += stage_python(venv,jail/'runtime')
    for p in [work,*work.rglob('*')]:
        if not p.is_symlink():
            os.chown(p,65534,65534)
            p.chmod(0o700 if p.is_dir() or p.stat().st_mode & 0o111 else 0o600)
    require(not compatibility or not omitted,'incomplete rehearsal input')
    phase = 'systemd sandbox'
    props = ['RootDirectory='+str(jail),'BindReadOnlyPaths=/usr',
             'User=nobody','Group=nogroup','PrivateNetwork=yes','PrivateDevices=yes',
             'MountAPIVFS=yes','ProtectProc=invisible','NoNewPrivileges=yes','CapabilityBoundingSet=',
             'RestrictNamespaces=yes','RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK',
             'MemoryMax=4G','CPUQuota=180%','TasksMax=350','RuntimeMaxSec=1200','LimitCORE=0',
             'WorkingDirectory=/work','UMask=0077','Nice=15']
    args = ['systemd-run','--wait','--pipe','--collect','--quiet']
    result = subprocess.run(args+['--property='+p for p in props]+[
        '/usr/bin/env','-i','/usr/bin/python3','-IB','/stage.py','--inside','/runtime/bin/python',os.readlink('/proc/self/ns/net'),
        'compatibility' if compatibility else 'backend' if backend_only else 'full'],stdin=subprocess.DEVNULL)
    require(result.returncode==0, 'sandbox exit '+str(result.returncode))
    print('STAGING_CHECKS_DONE_REVIEW_OMISSIONS' if omitted else 'STAGING_ONLY_COMPLETE')


if __name__ == '__main__':
    try:
        if sys.argv[1:2] == ['--inside']:
            inside(sys.argv[2],sys.argv[3],sys.argv[4]!='full',sys.argv[4]=='compatibility')
        else:
            main()
    except Exception as exc:
        print('STOP',phase,type(exc).__name__,getattr(exc,'errno',None),
              'line',__import__('traceback').extract_tb(exc.__traceback__)[-1].lineno,flush=True)
        raise SystemExit(1)
