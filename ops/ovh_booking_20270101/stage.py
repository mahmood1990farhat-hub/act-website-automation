"""Isolated ACT R2 rehearsal. No install, service switch, production DB or workflow actions."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.request

# Pinned application commit on #129. Never use a moving branch or a whole checkout.
REF = "c32956c239e033d7a4d37246b35557beda87c06a"
RAW = "https://raw.githubusercontent.com/mahmood1990farhat-hub/act-website-automation/"
HELPER = "5db3b1d970a4a1d37054c0a3fd925f19129997a7/ops/ovh_journey_20261229/stage.py"
HELPER_HASH = "83f65f4c2a381ec59bab29fb3429ce519e9f4c3f9bd7f646715a3d372d5964cf"
ROOTS = {
    "backend": Path("/srv/act/backend/releases/journey-b08ad81-174b8eed"),
    "web": Path("/srv/act/website/build-journey-4d0c0b7-174b8eed"),
}
PYTHON = Path("/srv/act/backend/runtimes/recovery-py311-4f3efd47ae20")
NODE = Path("/srv/act/website/runtimes/recovery-node24-45c1dfa1aa48/node")
PROJECT = {"backend": "act_backend-main", "web": "act_website-main"}
# R1 (None = must be absent), #129, expected overlay. Test files never enter the overlay.
FILES = {
    'backend/apps/trips/serializers/trip.py': (
        '61440754e55a4af70dec877c3848a25c15ab028e83eb0026d3092a186c654b1b',
        'b9937f36a9dc8c40e7c0dc2a1e53e3d409123050a96a25268e9ef352a3171071',
        'fce66538d80bb8cc1b09c1046143955777dff34cc967e82f916562f0e0ce4c9e',
    ),
    'backend/apps/trips/services/customer_documents.py': (
        'b73ca77d419bec504f3ab7463f9ac59fa297dd42ca3deefa5d06a00770e23b16',
        '1bdcf5c0121c45bbac8275228df08f6be2d2917b4f39c121e689b39f41b718c0',
        '1bdcf5c0121c45bbac8275228df08f6be2d2917b4f39c121e689b39f41b718c0',
    ),
    'backend/apps/trips/services/localized_documents.py': (
        'cdd7ccae76b3092389c0fdc1bc56f2390d8460beb5c5023379acdd72c1fc3607',
        '3067ba13055da89777a9425c539983e58d11f70018a7d259e58715face702485',
        '3067ba13055da89777a9425c539983e58d11f70018a7d259e58715face702485',
    ),
    'backend/apps/trips/services/pdf_generator.py': (
        '83b40ddb834c124b7188a5d499170d4755f6968d268323df9e73d81725700885',
        'ce18d6870611ee7dc7593dbd0d60583e1dc4e6a56bd492b5dfd89c0abacd3b0c',
        'ce18d6870611ee7dc7593dbd0d60583e1dc4e6a56bd492b5dfd89c0abacd3b0c',
    ),
    'backend/apps/trips/templates/pdf/booking_confirmation.html': (
        '733b7c94b0e2217babefc0996e40b731705612d36a27e3e7d18f4c24b2042d00',
        '6df18ddcc7768b2a1b1d52b87c659f6fed11dc665d6321d416452859f232c885',
        '6df18ddcc7768b2a1b1d52b87c659f6fed11dc665d6321d416452859f232c885',
    ),
    'backend/apps/trips/views/calculate_trip_cost.py': (
        '21707f2c1ffd6b87852eab7ff0016f3fa1a62c056bcf691d9f9fb86f21e38d34',
        'b301abc4f85a2daf936a404e931e66e10fe8e0d90188f17d5fd936bbc10ce5cf',
        'd5b03b51b3aa51be27ad0b005dc5e3df2f6d24a8749c9aab23f5443bffe83f04',
    ),
    'backend/apps/trips/views/initiate_payment.py': (
        '32630b9dcc825743379f0dde6bb59d2a9328bcc9574866127d980ab1edafdf2c',
        '6efb1695ad8dc2715776e677d10d886eb4aadf05b8e1b6f9ee0eb85bd521caf7',
        '6efb1695ad8dc2715776e677d10d886eb4aadf05b8e1b6f9ee0eb85bd521caf7',
    ),
    'backend/apps/trips/views/user_trip.py': (
        'c899b01dd25c7428dac41617b9383ebaa902c765e48bed84a810237e985b33b8',
        '41a951862ccdaa72f67a1970c59a3b89bfcb6e5b62548e654db6a44173fe0ac7',
        '41a951862ccdaa72f67a1970c59a3b89bfcb6e5b62548e654db6a44173fe0ac7',
    ),
    'web/src/components/_components/bookTaxi/ChooseCar.tsx': (
        '32695b07fd93d7ea42695c423dcead8b3502ff56e3ccdecf9db6a47ecab5c093',
        '735000d9841067f742300783188261511366113437af3294286df0cc8d8e10f2',
        '735000d9841067f742300783188261511366113437af3294286df0cc8d8e10f2',
    ),
    'web/src/components/_components/bookTaxi/ConfirmFlightDetails.tsx': (
        'fa307cf50ac57168c3202e6a27f397ac3ea73b3abd5b6dc467e923b99038af6c',
        'dfeb3373456a3bf892fac1343a1eb419db7f74837f2663af31c8fbbc1564fde3',
        'dfeb3373456a3bf892fac1343a1eb419db7f74837f2663af31c8fbbc1564fde3',
    ),
    'web/src/components/_components/bookTaxi/index.tsx': (
        '2b9c136402bc84a6985bdef89824015c73125e322917eeb1bbc87a8e62aa5afb',
        '5a98cad5a6a49921e042442d7cdb5b0915b66d85cb61f3b3a5b8572449edc7de',
        '6f6dd4b5537f9fc546ffe6c1b6ff82d45a000e201e1160781cb8bbec7786c7b0',
    ),
    'web/src/components/_components/stripe/CheckoutForm.tsx': (
        '24344f95754a66e34a05336c03f19cbf3e01fc4a0d24443a906d7ef57902f130',
        'd9d420b7ff0658dcb5714c3bd9d3ddb94acf4c03faad5109cb5002479adbe0c2',
        'd9d420b7ff0658dcb5714c3bd9d3ddb94acf4c03faad5109cb5002479adbe0c2',
    ),
    'web/src/dictionaries/customer-runtime.json': (
        'c85f8e5766e64a42cec3b78cf43afa9376033f03251df52c1c4563c475cc9be4',
        'cb8adf2d3713e072a660d6338ea71ab1e5ec41b687b36033055a27e774d25355',
        'bcfe6006c9eea03b45990d3bf165bfccdbb48c072cfd8e69da4b18e7d7cfab09',
    ),
    'web/src/lib/api/postData.ts': (
        '297801392cfa64ffb4e2ddd4cc9da224cc25e2e44e37c3273c7aa9c44cf8bd54',
        '3a9da506cc6bff6edd89c536ccd5742b233e04e76acaada91eb7a0b07703b0ed',
        '3a9da506cc6bff6edd89c536ccd5742b233e04e76acaada91eb7a0b07703b0ed',
    ),
    'web/src/lib/passenger-fare.ts': (
        None,
        'b25b4e0f50dd99b25aa50233db9e4bfb1bc58655c23c9107d57e9076ba634176',
        'b25b4e0f50dd99b25aa50233db9e4bfb1bc58655c23c9107d57e9076ba634176',
    ),
}
SUPPORT = {
    'apps/accounts/customer_messages.py': '83b1bcb3d0156d946b5579c20ecfcd3bb0294073e39491f41c7c4ed9c5122785',
    'apps/trips/services/booking_details_formatter.py': '0ff3796f5db5e2306cbb697753e3b461604463df91fe5f39e793d05404587832',
    'apps/trips/services/customer_language.py': '7bc23712d135774571a8cf9d8f6362218845a62ee2f1860dc832c5e8dc3a17fc',
    'apps/trips/services/document_locales/de.json': '35c06545681d0bdab8062a1f0b3275a8837201b95e3c922aab623e207a73fc40',
    'apps/trips/services/document_locales/es.json': '5d6cd835f51b27dbc350ccd9d034c1b40a0fa7f8bb45d1f6997f2710c0c7c72b',
    'apps/trips/services/document_locales/fr.json': 'f4563d4660b5f01384237b410b28cb7e9a83dcb4c542e45566c423a889731eb7',
    'apps/trips/services/document_locales/tr.json': 'cf3da9b074373199853bc1d773147babdce756620d63e6e8596273d76d322005',
    'apps/trips/services/document_locales/zh-CN.json': '6bfac74c3c93cf983eeddcbf0d60ad2e70b46791955a81797303590de273ec0a',
    'apps/trips/templates/customer/arabic_confirmation.html': '43498ed95c3f366ccf823926d86794def79ed8f5b392bbc3c91bee99224c28a9',
    'apps/trips/templates/customer/localized_confirmation.html': '870943e59d5bcf2031a97633fae690fa053af46a2f7e524556e472270dc4d761',
    'apps/trips/templates/emails/admin_booking_notification.html': 'ee95e232970c2a0bbf34535606d6e3d6d821f88b46d9877e300d4b89e897022f',
    'apps/trips/templates/emails/trip_accepted_passenger.html': '419590a5fe3923f0e6ce7271d41b7ee076211c5e8a005866f9d8c26aca7857f7',
    'apps/trips/templates/emails/trip_cancelled_passenger.html': 'd11135f9ff641d9d777f88cb9a7a38653198803e2e61fcfe7aa983b7316956f8',
    'apps/trips/templates/emails/trip_driver_details_passenger.html': '4a8524a78f479d117574da5226424c76c9b11fb69883e317d86967cef660ae8d',
    'utils/common/email.py': '06cc6c8880d27dfebf92f3700088b9eed8e26cf90786f561db3698a73d7432d9',
    'utils/common/twilio_verify.py': '7cda19873e88335b41ea3a53c384dcf0c1309de70fc23b8225ac7890a00c1d6d',
}
TESTS = {
    'backend/apps/trips/tests/test_customer_language.py': '171f5f1f2bb6292a764b801c0965c11ede474f3a0b30f5b5ff25c0cea780750e',
    'backend/apps/trips/tests/test_passenger_fare_privacy.py': 'cc6ac6a0abf52695b3170e681a434a3367dea414619cf94e6b63b1c637e6b814',
    'web/tests/check-passenger-fare.cjs': '2f7886356f126b58effb333e5ebf8ef11b20c0e51488c79c3e92b2f6c713669f',
}
phase = "arguments"


def require(ok, reason):
    if not ok:
        raise SystemExit("STOP " + reason)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def checked(data, expected, label):
    require(digest(data) == expected, "hash mismatch " + label)
    return data


def local(root, name, expected):
    file = root / name
    require(not file.is_symlink() and file.resolve() == file, "link " + name)
    if expected is None:
        require(not file.exists(), "unexpected existing file " + name)
        return b""
    require(file.is_file() and file.stat().st_size < 2_000_000, "missing or large " + name)
    return checked(file.read_bytes(), expected, name)


def fetch(relative, expected):
    url = RAW + relative
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=25) as response:
                require(response.geturl() == url, "redirect")
                data = response.read(2_000_000)
            return checked(data, expected, relative)
        except OSError:
            if attempt == 2:
                raise SystemExit("STOP download " + relative)


def remote(area, path, expected):
    return fetch("/".join((REF, PROJECT[area], path)), expected)


def once(text, old, new):
    require(text.count(old) == 1, "source anchor")
    return text.replace(old, new, 1)


def reconcile(name, original, proposed):
    """Keep R1-specific behaviour in the four files with divergent ancestry."""
    if name == "backend/apps/trips/views/calculate_trip_cost.py":
        text = proposed.decode()
        text = once(text, "from utils.utils_trip import prepare_trip_data\n",
                    "from utils.utils_trip import prepare_trip_data\n"
                    "from apps.trips.services.route_preview import read_route_proof\n")
        text = once(text, "raw_data = remove_empty_values(request.data)\n",
                    "raw_data = remove_empty_values(request.data)\n        raw_data.pop('route_proof', None)\n")
        return once(text, "res = get_route_with_distance(",
                    "res = read_route_proof(request.data) or get_route_with_distance(").encode()
    if name == "backend/apps/trips/serializers/trip.py":
        text, draft = original.decode(), proposed.decode()
        mixin = draft[draft.index("class PassengerFareFields:"):draft.index("class TripSerializer(")]
        text = once(text, "class TripSerializer(", mixin + "class TripSerializer(PassengerFareFields, ")
        for cls in ("TripWithStopPointBasicSerializer", "TripWithStopPointSerializer"):
            text = once(text, "class " + cls + "(DriverTripProjection,",
                        "class " + cls + "(PassengerFareFields, DriverTripProjection,")
        return text.encode()
    if name == "web/src/components/_components/bookTaxi/index.tsx":
        text = original.decode()
        text = once(text, "  airport_vat: number;", "  airport_vat?: number;")
        for field in ("base_trip_cost", "transfer_fare", "min_adjustment", "regular_vat"):
            text = once(text, "  " + field + ": number;\n", "")
        text = once(text, "                <ChooseCar\n",
                    "                <ChooseCar\n"
                    "                  passengerCount={formDetails.adults + formDetails.children + formDetails.infants}\n")
        for first, last in (("cost: SelectedCar ?", "airport_vat: SelectedCar"),
                            ("regular_vat: SelectedCar", "total_cost: SelectedCar")):
            i = text.index("                    " + first)
            text = text[:i] + text[text.index("                    " + last, i):]
        return once(text, "bookingTotal={paymentTotal ?? SelectedCar?.total_cost ?? 0}",
                    "bookingTotal={paymentTotal ?? 0}").encode()
    if name == "web/src/dictionaries/customer-runtime.json":
        old, new = json.loads(original), json.loads(proposed)
        require(old.keys() == new.keys(), "language drift")
        for locale, values in old.items():
            for key in ("vehicleTotal", "approxPerson", "includedAirport", "quoteChanged", "newQuote"):
                require(key not in values and new[locale][key], "message drift")
                values[key] = new[locale][key]
        return (json.dumps(old, ensure_ascii=False, indent=2) + "\n").encode()
    return proposed


def baseline(roots):
    result = {}
    for key, (before, _, _) in FILES.items():
        area, name = key.split("/", 1)
        result[key] = local(roots[area], name, before)
    for name, expected in SUPPORT.items():
        result["backend/" + name] = local(roots["backend"], name, expected)
    return result


def assemble(original, reader):
    overlay, checks = {}, {}
    for key, (_, source, result) in FILES.items():
        area, path = key.split("/", 1)
        data = reconcile(key, original[key], reader(area, path, source))
        overlay[key] = checked(data, result, key)
        if key.endswith(".py"):
            compile(data, path, "exec")
    for key, expected in TESTS.items():
        area, path = key.split("/", 1)
        checks[key] = reader(area, path, expected)
    receipt = digest(json.dumps({k: digest(v) for k, v in overlay.items()}, sort_keys=True).encode())
    print("R2_OVERLAY_VERIFIED", len(overlay), "SHA256", receipt, flush=True)
    return overlay, checks



def check_services():
    for name, area in (("full-api", "backend"), ("full-confirm", "backend"), ("dev-web", "web")):
        unit = "act-" + name + ".service"
        def prop(key):
            return subprocess.check_output(
                ["/usr/bin/systemctl", "show", unit, "--property=" + key, "--value"],
                text=True, timeout=10, stderr=subprocess.DEVNULL).strip()
        pid = int(prop("MainPID"))
        require(pid > 1 and prop("ActiveState") == "active" and
                prop("WorkingDirectory") == str(ROOTS[area]) and
                Path("/proc", str(pid), "cwd").resolve(strict=True) == ROOTS[area], "service " + name)


def inside(namespace):
    require(os.geteuid() == 65534 and Path.cwd() == Path("/work"), "sandbox identity")
    require(os.readlink("/proc/self/ns/net") != namespace and
            [s.split(":")[0].strip() for s in Path("/proc/self/net/dev").read_text().splitlines()[2:]] == ["lo"],
            "network isolation")
    require(not any(Path(p).exists() for p in ("/srv/act", "/run/postgresql", "/run/credentials")), "isolation")
    print("PRIVATE_LOOPBACK_VERIFIED", flush=True)
    env = dict(PATH="/tools:/usr/bin:/bin", HOME="/work", LANG="C.UTF-8", LC_ALL="C.UTF-8",
               PYTHONDONTWRITEBYTECODE="1", NEXT_TELEMETRY_DISABLED="1", CI="1")
    def run(name, area, args, expected=None):
        print("RUN", name, flush=True)
        result = subprocess.run(args, cwd="/work/" + area, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=720)
        text = result.stdout.decode(errors="replace")
        if result.returncode or (expected and expected not in text):
            # Never relay application output or environment values.
            categories = sorted(set(re.findall(
                r"\b(?:[A-Za-z]{1,38}Error|TS\d{4}|MODULE_NOT_FOUND|EACCES|ENOMEM|EROFS|ENOSPC)\b", text)))
            print("FAIL", name, result.returncode, categories[:8], flush=True)
            raise SystemExit(1)
        print("PASS", name, expected or "", flush=True)

    run("backend", "backend", ["/runtime/bin/python", "-B", "-m", "unittest",
        "apps.trips.tests.test_customer_language", "apps.trips.tests.test_passenger_fare_privacy"], "Ran 19 tests")
    run("passenger_fare", "web", ["/node", "tests/check-passenger-fare.cjs"], "PASS passenger fare")
    run("website_build", "web", ["/node", "node_modules/next/dist/bin/next", "build"])
    require(Path("web/.next/BUILD_ID").is_file() and Path("web/.next/static").is_dir(), "incomplete build")


def rehearse(jail, helper, old, overlay, tests):
    jail.mkdir()
    jail.chmod(0o755)
    for name in ("tmp", "run", "etc", "usr", "dev", "proc", "sys", "tools", "work"):
        (jail / name).mkdir()
        (jail / name).chmod(0o1777 if name == "tmp" else 0o755)
    for name in ("bin", "sbin", "lib", "lib64"):
        (jail / name).symlink_to("usr/" + name)
    for name in ("ld.so.cache", "nsswitch.conf", "hosts", "localtime", "services"):
        src = Path("/etc") / name
        if src.is_file():
            shutil.copyfile(src, jail / "etc" / name)
            (jail / "etc" / name).chmod(0o644)
    for name, value in (("passwd", "nobody:x:65534:65534:nobody:/work:/usr/sbin/nologin\n"),
                        ("group", "nogroup:x:65534:\n")):
        path = jail / "etc" / name
        path.write_text(value)
        path.chmod(0o644)
    helper["stage_math_links"](jail)
    require(not helper["stage_python"](PYTHON, jail / "runtime"), "python copy")
    shutil.copyfile(NODE, jail / "node")
    (jail / "node").chmod(0o755)
    (jail / "tools/node").symlink_to("../node")
    shutil.copyfile(__file__, jail / "r2.py")
    (jail / "r2.py").chmod(0o644)
    work = jail / "work"
    web = ROOTS["web"]
    modules = helper["dependency_root"](web, web.parent)
    require(modules == web / "node_modules", "dependency location")
    require(not helper["copy_sources"](web, work / "web", False, modules), "website copy incomplete")
    # Only test fixtures and named, checked application files are needed on the Python side.
    backend = {k: v for k, v in old.items() if k.startswith("backend/")}
    for name, content in {**backend, **overlay, **tests}.items():
        path = work / name
        require(path.resolve() == path and not path.is_symlink(), "invalid copy target")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.chmod(0o600)
        path.write_bytes(content)
    for path in [work, *work.rglob("*")]:
        if not path.is_symlink():
            os.chown(path, 65534, 65534)
            path.chmod(0o700 if path.is_dir() or path.stat().st_mode & 0o111 else 0o600)
    props = ["RootDirectory=" + str(jail), "BindReadOnlyPaths=/usr", "User=nobody", "Group=nogroup",
             "PrivateNetwork=yes", "PrivateDevices=yes", "MountAPIVFS=yes", "ProtectProc=invisible",
             "NoNewPrivileges=yes", "CapabilityBoundingSet=", "RestrictNamespaces=yes",
             "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK", "MemoryMax=4G", "CPUQuota=180%",
             "TasksMax=350", "RuntimeMaxSec=1000", "LimitCORE=0", "WorkingDirectory=/work", "UMask=0077", "Nice=15"]
    cmd = ["/usr/bin/systemd-run", "--wait", "--pipe", "--collect", "--quiet"]
    cmd += ["--property=" + p for p in props]
    cmd += ["/usr/bin/env", "-i", "/usr/bin/python3", "-IB", "/r2.py",
            "--inside", os.readlink("/proc/self/ns/net")]
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL)
    require(result.returncode == 0, "isolated check failed")


def main(args):
    global phase
    if len(args) == 2 and args[0] == "--inside":
        return inside(args[1])
    if len(args) == 4 and args[0] == "--offline":
        roots = {k: Path(v).resolve(strict=True) for k, v in zip(PROJECT, args[1:3])}
        repo = Path(args[3]).resolve(strict=True)
        assemble(baseline(roots), lambda area, name, sha: local(repo / PROJECT[area], name, sha))
        print("OFFLINE_ONLY")
        return
    require(args == ["--stage"], "use --offline BACKEND WEBSITE CHECKOUT or --stage")
    require(os.geteuid() == 0 and socket.gethostname() == "vps-746cb6a8", "host or user")
    os.umask(0o077)
    phase = "baseline"
    for path in (*ROOTS.values(), NODE, PYTHON):
        require(path.resolve(strict=True) == path, "runtime path")
    check_services()
    require(shutil.disk_usage("/var/tmp").free > 12 * 1024**3, "space")
    old = baseline(ROOTS)
    print("R1_AND_SUPPORT_FILES_MATCH", flush=True)
    phase = "verified downloads"
    overlay, tests = assemble(old, remote)
    # Reuse only the copy and isolation helpers from the previously reviewed R1 script.
    helper = {"__name__": "r1_copy_helpers"}
    exec(compile(fetch(HELPER, HELPER_HASH), "r1_copy_helpers", "exec"), helper)
    phase = "private rehearsal"
    with tempfile.TemporaryDirectory(prefix="act-r2-check-", dir="/var/tmp") as scratch:
        rehearse(Path(scratch) / "root", helper, old, overlay, tests)
    phase = "readback"
    check_services()
    baseline(ROOTS)
    print("R2_STAGING_PASSED_NO_ACTIVATION")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception as exc:
        raise SystemExit("STOP " + phase + " " + type(exc).__name__) from None
