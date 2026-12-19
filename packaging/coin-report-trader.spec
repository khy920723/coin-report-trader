# PyInstaller 설정(M0 명세 3.9절).
#   - 폴더형(onedir), 창 모드, UPX 끔
#   - 결과: dist/coin-report-trader/coin-report-trader.exe (Linux에서는 확장자 없음)
# 실행(저장소 루트에서): uv run pyinstaller packaging/coin-report-trader.spec --noconfirm --clean
#
# 라이선스 고지: exe 옆에 NOTICE.txt(LGPL-3.0 4(a)의 눈에 띄는 고지)를 두고, 원문과 목록은
# dist/coin-report-trader/_internal/licenses/ 아래에 넣는다. 대상은 번들에 든 제3자 것이다:
#   PySide6·Qt(LGPL-3.0과 GPL-3.0 원문), Python 런타임(그 안의 외부 소프트웨어 고지 포함),
#   PyInstaller 부트로더와 런타임 훅, 그 밖에 번들에 든 Python 패키지(httpx, certifi, keyring과 그것들이
#   끌어오는 것. 패키지마다 licenses/<이름>/에 제 라이선스 파일을 둔다). 이 저장소의 코드는 라이선스를
#   두지 않으므로 앱의 LICENSE는 없다.
# 런타임 패키지의 *.dist-info 폴더도 그대로 들어간다.
# 번들에 든 패키지는 Analysis의 결과(모듈과 바이너리)에서 정한다. 그래서 운영체제마다 실제로 든 것만
# 적힌다. components.txt의 글은 빌드 로그에도 그대로 찍힌다.
#
# QtNetwork(M1 명세 3.8.1): 한 번 더 켜기의 로컬 소켓(QLocalServer, QLocalSocket)에 쓰려고 넣는다.
# 앱은 QtNetwork로 네트워크에 나가지 않으므로 Qt의 TLS 플러그인(plugins/tls)과, QtNetwork 훅이 그
# 플러그인을 위해 모으는 OpenSSL 라이브러리는 넣지 않는다(Python의 `_ssl` 등이 import하는 것은 둔다).
#
# 판 정보(M1 명세 3.15): `src/coin_report_trader/__init__.py`의 글에서 `__version__`을 읽고(import하지
# 않는다), `packaging/version_info.py`의 `version_fields` 값으로 Windows의 `EXE(version=…)`을 만든다.
# 빌드 뒤에 만든 exe의 판 정보를 다시 읽어 "v{판}"의 두 글과 숫자 칸을 견준다(Windows에서만. 판 정보는
# Windows 실행 파일에만 있다).
#
# 안내 문서(M2 명세 3.16): 저장소의 `docs/guide.md`를 빌드한 폴더의 exe 옆에 `guide.md`로 그대로 복사한다
# (`NOTICE.txt`와 같은 자리. 글을 바꿔 쓰지 않고 `shutil.copyfile`). 빌드 뒤에 그 파일이 있고 비지 않았으며
# `docs/guide.md`와 바이트가 같은지 운영체제와 상관없이 본다.
#
# 빌드를 멈추는 경우: GPL로만 제공되는 Qt 모듈이 번들에 들어감, 개발·빌드 전용 패키지가 번들에
# 들어감, (Windows) Python·패키지 밖에서 가져온 바이너리가 섞임, 미리 넣은 모듈(REQUIRED_MODULES)이
# 번들에 없음, 번들에 든 패키지의 라이선스 이름이나 파일을 메타데이터에서 찾지 못함, 고지가 가리키는
# 파일이 없음, 빌드한 번들에 Qt의 TLS 플러그인이나 QtNetwork 훅이 모은 OpenSSL 라이브러리가 있음,
# `__version__`을 읽지 못하거나 꼴이 틀림, (Windows) 빌드한 exe의 판 정보가 다르거나 읽지 못함,
# 안내 문서가 없거나 비었거나 `docs/guide.md`와 바이트가 다름.

import importlib.metadata
import importlib.util
import re
import shutil
import sys
import sysconfig
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

APP_NAME = "coin-report-trader"
UNINSTALL_NAME = "uninstall"
EXE_SUFFIX = ".exe" if sys.platform == "win32" else ""
PACKAGE = "coin_report_trader"
ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
PACKAGING = ROOT / "packaging"
LICENSES = "licenses"
VERSION_TOKEN = "@PYSIDE6_VERSION@"
CERTIFI_VERSION_TOKEN = "@CERTIFI_VERSION@"
CERTIFI_LICENSE_TOKEN = "@CERTIFI_LICENSE@"
CERTIFI_SOURCE_TOKEN = "@CERTIFI_SOURCE@"
VERSION_LINE = re.compile(r'^__version__ = "([^"]*)"$', re.MULTILINE)

# 앱이 아직 import하지 않는 런타임 패키지(M1 명세 4절 5번). 미리 넣고, 번들에 들었는지 확인한다.
REQUIRED_MODULES = ["httpx", "certifi", "keyring", "keyring.backends.Windows"]
if sys.platform == "win32":
    # keyring의 Windows 백엔드가 쓰는 자격 증명 API(pywin32-ctypes)
    REQUIRED_MODULES.append("win32ctypes.pywin32.win32cred")
# 따로 적는 배포판: 앱 자신, PySide6·Qt(LGPL 고지), PyInstaller(부트로더·런타임 훅)
OWN_LINES = {APP_NAME, "pyside6-essentials", "shiboken6", "pyinstaller", "pyinstaller-hooks-contrib"}

# 오픈소스로는 GPL-3.0(또는 상용)으로만 제공되는 Qt 모듈의 바이너리 이름. 하나라도 번들에 들어가면
# 배포 전체가 GPL 조건을 따라야 하므로 빌드를 멈춘다. Qt 6.12의 라이선스 목록에 모듈 페이지 기준
# GPL 전용인 Charts, Data Visualization을 더했다. Designer는 GPL-3.0 + Qt GPL 예외(도구 출력만
# 예외)라 링크하면 GPL이다. Quick 3D는 이름으로 고른다: Qt6Quick3DSpatialAudio(Qt Multimedia, LGPL)와
# Qt 3D의 quick3dcoreplugin 등(LGPL)은 GPL 전용이 아니다.
GPL_ONLY_QT_BINARY = re.compile(
    r"canvaspainter|coap|qt6graphs|graphswidgets|grpc|httpserver|lottie|mqtt|networkauth"
    r"|qmlcompiler|qt6quick3d(?!spatialaudio)|qtquick3d|qquick3d|quick3dxr|quick3dphysics"
    r"|quick3dprofiler|assimp|quicktimeline|virtualkeyboard|qtvkb|waylandcompositor"
    r"|qt6charts|chartsqml|datavisualization|designer",
    re.IGNORECASE,
)


def app_version():
    """루트의 `__version__`(`src/coin_report_trader/__init__.py`의 글에서 읽는다. import하지 않는다)."""
    found = VERSION_LINE.findall((SRC / PACKAGE / "__init__.py").read_text(encoding="utf-8"))
    if len(found) != 1:
        raise SystemExit("src/coin_report_trader/__init__.py에서 __version__ = \"…\"를 하나 찾지 못했습니다.")
    return found[0]


def load_version_info():
    """`packaging/version_info.py`(PyPI의 `packaging`과 이름이 겹쳐 파일 경로로 읽는다)."""
    spec = importlib.util.spec_from_file_location("coin_report_trader_version_info", PACKAGING / "version_info.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def version_resource(fields):
    """`version_fields`의 값으로 만든 PyInstaller의 `VSVersionInfo`(Windows에서만 부른다)."""
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    strings = [StringStruct(name, text) for name, text in fields["strings"].items()]
    translation = [int(fields["language"], 16), int(fields["codepage"], 16)]
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=fields["filevers"], prodvers=fields["prodvers"]),
        kids=[
            StringFileInfo([StringTable(fields["language"] + fields["codepage"], strings)]),
            VarFileInfo([VarStruct("Translation", translation)]),
        ],
    )


def split_version(most, least):
    """판 정보의 두 DWORD를 네 자리 숫자로 푼다."""
    return (most >> 16, most & 0xFFFF, least >> 16, least & 0xFFFF)


def version_info_problems(exe_path, fields):
    """빌드한 exe의 판 정보를 다시 읽어 `fields`와 다른 것(Windows에서만 부른다)."""
    from PyInstaller.utils.win32.versioninfo import StringFileInfo, read_version_info_from_executable

    try:
        info = read_version_info_from_executable(str(exe_path))
    except Exception as exc:  # 읽지 못한 까닭을 그대로 알린다
        return [f"판 정보를 읽지 못했습니다: {type(exc).__name__}: {exc}"]
    if info is None or info.ffi is None:
        return ["판 정보가 없습니다"]
    strings = {
        struct.name: struct.val
        for kid in info.kids
        if isinstance(kid, StringFileInfo)
        for table in kid.kids
        for struct in table.kids
    }
    ffi = info.ffi
    found = {
        "ProductVersion": strings.get("ProductVersion"),
        "FileVersion": strings.get("FileVersion"),
        "filevers": split_version(ffi.fileVersionMS, ffi.fileVersionLS),
        "prodvers": split_version(ffi.productVersionMS, ffi.productVersionLS),
    }
    wanted = {
        "ProductVersion": fields["strings"]["ProductVersion"],
        "FileVersion": fields["strings"]["FileVersion"],
        "filevers": tuple(fields["filevers"]),
        "prodvers": tuple(fields["prodvers"]),
    }
    return [f"{name}: {found[name]!r} (기대 {wanted[name]!r})" for name in wanted if found[name] != wanted[name]]


def runtime_distributions():
    """pyproject.toml의 런타임 의존성 이름(버전 조건을 뗀 것)."""
    with (ROOT / "pyproject.toml").open("rb") as file:
        requirements = tomllib.load(file)["project"]["dependencies"]
    return [re.split(r"[\s;\[<>=!~]", requirement, maxsplit=1)[0] for requirement in requirements]


def canonical(name):
    """배포판 이름 정규화(PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def runtime_closure():
    """런타임 의존성과, 그 의존성 가운데 이 플랫폼에 설치되는 것의 정규화 이름."""
    from packaging.requirements import Requirement  # 빌드 환경에만 있으면 된다(PyInstaller 의존성)

    todo = list(runtime_distributions())
    seen = set()
    while todo:
        name = canonical(todo.pop())
        if name in seen:
            continue
        seen.add(name)
        for text in importlib.metadata.distribution(name).requires or []:
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                todo.append(requirement.name)
    return seen


def foreign_modules(module_names, owners, allowed):
    """번들 모듈 가운데 allowed 밖의 배포판(개발·빌드 전용)이 설치한 최상위 모듈.

    표준 라이브러리 모듈은 owners(packages_distributions)에 없으므로 걸리지 않는다.
    """
    found = set()
    for module_name in module_names:
        top = module_name.split(".")[0]
        distributions = {canonical(d) for d in owners.get(top, [])}
        if distributions and not distributions & allowed:
            found.add(top)
    return sorted(found)


def without_software_opengl(binaries):
    """opengl32sw.dll(Mesa llvmpipe 소프트웨어 OpenGL)을 뺀다.

    위젯 앱은 래스터로 그려 쓰지 않고, 넣으면 Mesa(MIT, BSL-1.0) 고지가 더 필요하다.
    """
    return [
        entry
        for entry in binaries
        if entry[0].replace("\\", "/").rsplit("/", 1)[-1].lower() != "opengl32sw.dll"
    ]


def slashed(path):
    return str(path).replace("\\", "/")


def is_qt_tls_plugin(dest):
    """번들 경로가 Qt의 TLS 플러그인(PySide6 아래 plugins/tls/)인지."""
    parts = slashed(dest).lower().split("/")
    return parts[0] == "pyside6" and any(
        part == "plugins" and parts[index + 1 : index + 2] == ["tls"]
        for index, part in enumerate(parts)
    )


def qtnetwork_openssl_sources():
    """QtNetwork 훅이 Qt의 TLS 플러그인을 위해 모으는 OpenSSL 라이브러리의 원본 경로."""
    from PyInstaller.utils.hooks.qt import pyside6_library_info

    return {slashed(Path(source).resolve()) for source, _dest in pyside6_library_info.collect_qtnetwork_files()}


def names_imported_outside_qt(binaries, skipped_sources):
    """PySide6·shiboken6 밖의 바이너리(Python 확장 모듈 등)가 import하는 공유 라이브러리 이름(소문자).

    skipped_sources(QtNetwork 훅이 모은 OpenSSL 자신)는 세지 않는다. libssl이 libcrypto를 import해도
    그것만으로 libcrypto를 남기지 않게 한다.
    """
    from PyInstaller.depend import bindepend

    names = set()
    for dest, source, _kind in binaries:
        if slashed(dest).lower().startswith(("pyside6/", "shiboken6/")):
            continue
        if slashed(Path(source).resolve()) in skipped_sources:
            continue
        names |= {name.replace("\\", "/").rsplit("/", 1)[-1].lower() for name, _full in bindepend.get_imports(source)}
    return names


def without_qt_tls(binaries):
    """Qt의 TLS 플러그인과, QtNetwork 훅이 모았고 Qt 밖의 바이너리가 쓰지 않는 OpenSSL 라이브러리를 뺀다.

    돌려주는 것: (남은 binaries, 번들에 없어야 할 OpenSSL 파일 이름의 집합). 이름의 집합은 훅이 모으는
    OpenSSL 가운데 Qt 밖의 바이너리가 쓰지 않는 것이고, 빌드 뒤의 검사(`qt_tls_left_in`)가 쓴다.
    """
    openssl = qtnetwork_openssl_sources()
    needed = names_imported_outside_qt(binaries, openssl)
    unwanted = {source.rsplit("/", 1)[-1].lower() for source in openssl} - needed
    kept = []
    for entry in binaries:
        dest, source, _kind = entry
        if is_qt_tls_plugin(dest):
            continue
        if slashed(Path(source).resolve()) in openssl and slashed(dest).rsplit("/", 1)[-1].lower() in unwanted:
            continue
        kept.append(entry)
    return kept, unwanted


def qt_tls_left_in(folder, openssl_names):
    """빌드한 번들 폴더에 남은 Qt의 TLS 플러그인과 openssl_names의 파일(번들 안의 상대 경로)."""
    left = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        relative = slashed(path.relative_to(folder))
        if is_qt_tls_plugin(relative) or path.name.lower() in openssl_names:
            left.append(relative)
    return left


def binaries_outside(binaries, roots):
    """roots(Python 설치, 가상 환경, 저장소) 밖에서 모은 바이너리의 번들 경로.

    PATH에 있던 다른 프로그램의 DLL(예: 러너의 OpenSSL)이 섞이는 것을 막는다. Microsoft Universal
    CRT(ucrtbase.dll, api-ms-win-*.dll)는 PyInstaller가 Windows에서 일부러 모으는 시스템 런타임이라
    허용한다.
    """
    prefixes = tuple(root.replace("\\", "/").lower().rstrip("/") + "/" for root in roots)

    def is_ucrt(dest):
        name = dest.replace("\\", "/").rsplit("/", 1)[-1].lower()
        return name == "ucrtbase.dll" or (name.startswith("api-ms-win-") and name.endswith(".dll"))

    return sorted(
        dest
        for dest, source, _kind in binaries
        if not is_ucrt(dest) and not str(source).replace("\\", "/").lower().startswith(prefixes)
    )


def license_files(distribution):
    dist = importlib.metadata.distribution(distribution)
    names = ("LICENSE", "LICENCE", "COPYING", "NOTICE")
    return [Path(dist.locate_file(f)) for f in dist.files or [] if f.name.upper().startswith(names)]


def python_license_files():
    stdlib = Path(sysconfig.get_paths()["stdlib"])
    for candidate in (Path(sys.base_prefix) / "LICENSE.txt", stdlib / "LICENSE.txt"):
        if candidate.is_file():
            return [candidate]
    raise SystemExit("빌드에 쓴 Python의 LICENSE.txt를 찾지 못했습니다(licenses/python).")


def license_name(distribution):
    """PySide6·PyInstaller 줄의 라이선스 글(M0 그대로): License-Expression, License 순."""
    metadata = importlib.metadata.metadata(distribution)
    return metadata.get("License-Expression") or metadata.get("License") or "dist-info 참고"


def package_license_name(distribution):
    """새로 든 패키지의 라이선스 이름: License-Expression, 한 줄의 License, 분류자 순. 없으면 None."""
    metadata = importlib.metadata.metadata(distribution)
    expression = (metadata.get("License-Expression") or "").strip()
    if expression:
        return expression
    text = (metadata.get("License") or "").strip()
    if text and "\n" not in text and len(text) <= 80:
        return text
    prefix = "License :: OSI Approved :: "
    names = [c.removeprefix(prefix) for c in metadata.get_all("Classifier") or [] if c.startswith(prefix)]
    return " / ".join(names) or (text.splitlines()[0] if text else None)


def source_url(distribution):
    """메타데이터에 적힌 소스 주소(Project-URL의 Source류, 없으면 Homepage류). 없으면 None."""
    metadata = importlib.metadata.metadata(distribution)
    urls = {}
    for entry in metadata.get_all("Project-URL") or []:
        label, _, url = entry.partition(",")
        urls[label.strip().lower()] = url.strip()
    for label in ("source", "source code", "repository", "homepage", "home"):
        if urls.get(label):
            return urls[label]
    return (metadata.get("Home-page") or "").strip() or None


def bundled_distributions(toc_entries, owners):
    """번들의 모듈과 바이너리를 설치한 배포판의 정규화 이름. 표준 라이브러리는 owners에 없다."""
    found = set()
    for dest, _source, _kind in toc_entries:
        top = dest.replace("\\", "/").split("/")[0].split(".")[0]
        found |= {canonical(d) for d in owners.get(top, [])}
    return found


def dist_license_files(distribution):
    """배포판의 *.dist-info 안에 든 라이선스 파일(License-File 메타데이터와 LICENSE·COPYING·NOTICE 이름)."""
    dist = importlib.metadata.distribution(distribution)
    declared = {Path(name).name for name in dist.metadata.get_all("License-File") or []}
    names = ("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")
    found = {}
    for file in dist.files or []:
        if not any(part.endswith(".dist-info") for part in file.parts):
            continue
        if file.name in declared or file.name.upper().startswith(names):
            found.setdefault(file.name, Path(dist.locate_file(file)))
    return [found[name] for name in sorted(found)]


def third_party_licenses(distributions):
    """OWN_LINES 밖의 번들 배포판마다 (이름, 버전, 라이선스 이름, 라이선스 파일들, 소스 주소, 폴더)."""
    entries = []
    unknown = []
    for name in sorted(distributions - OWN_LINES):
        dist = importlib.metadata.distribution(name)
        files = dist_license_files(name)
        license = package_license_name(name)
        if not files or not license:
            unknown.append(f"{name}(라이선스 {'이름' if not license else '파일'}을 메타데이터에서 찾지 못함)")
            continue
        entries.append(
            (dist.metadata["Name"], dist.version, license, files, source_url(name), f"{LICENSES}/{name}")
        )
    if unknown:
        raise SystemExit("라이선스를 알 수 없는 패키지가 번들에 들어갔습니다: " + ", ".join(unknown))
    return entries


def components_text(pyside_version, packages):
    """_internal/licenses/components.txt: 번들에 든 제3자 구성 요소의 목록."""
    python = ".".join(str(part) for part in sys.version_info[:3])
    tools = [(name, importlib.metadata.version(name)) for name in ("pyinstaller", "pyinstaller-hooks-contrib")]
    lines = [
        "Coin Report Trader: 번들에 든 제3자 구성 요소 / Bundled third-party components",
        "",
        f"- Python {python} (PSF-2.0, 안의 외부 소프트웨어 고지 포함): licenses/python/",
        "- SQLite (Python의 sqlite3, public domain)",
    ]
    for name in ("PySide6-Essentials", "shiboken6"):
        version = importlib.metadata.version(name)
        lines.append(f"- {name} {version} ({license_name(name)}): licenses/LGPL-3.0.txt, licenses/GPL-3.0.txt, *.dist-info")
    lines.append(f"- Qt {pyside_version} (PySide6-Essentials에 들어 있다, LGPL-3.0으로 사용)")
    for display, version, license, files, url, folder in packages:
        shown = ", ".join(f"{folder}/{path.name}" for path in files)
        source = f" 소스: {url}" if url else ""
        lines.append(f"- {display} {version} ({license}): {shown}{source}")
    for name, version in tools:
        lines.append(f"- {name} {version} (부트로더·런타임 훅, {license_name(name)}): licenses/{name}/")
    return "\n".join(lines) + "\n"


GUIDE_SOURCE = ROOT / "docs" / "guide.md"
GUIDE_NAME = "guide.md"


def guide_copy_problems(source: Path, copied: Path) -> list[str]:
    """빌드한 폴더의 안내 문서가 `docs/guide.md`와 같은지 본다(M2 명세 3.16). 같으면 빈 목록이다.

    파일이 있고, 비지 않았고, 원본과 바이트가 같아야 한다. 운영체제와 상관없이 본다.
    """
    if not copied.is_file():
        return [f"{GUIDE_NAME}이 없습니다"]
    data = copied.read_bytes()
    if not data:
        return [f"{GUIDE_NAME}이 비었습니다"]
    if data != source.read_bytes():
        return [f"{GUIDE_NAME}가 docs/guide.md와 바이트가 다릅니다"]
    return []


try:
    VERSION_FIELDS = load_version_info().version_fields(app_version())
except ValueError as exc:
    raise SystemExit(f"판 정보를 만들지 못했습니다: {exc}") from exc

datas = [
    (str(PACKAGING / "licenses" / "LGPL-3.0.txt"), LICENSES),
    (str(PACKAGING / "licenses" / "GPL-3.0.txt"), LICENSES),
]
for name in runtime_distributions():
    datas += copy_metadata(name, recursive=True)
# exe에 PyInstaller 부트로더(GPL + 예외)와 런타임 훅이 들어간다.
for tool in ("pyinstaller", "pyinstaller-hooks-contrib"):
    datas += [(str(path), f"{LICENSES}/{tool}") for path in license_files(tool)]
# Python 런타임: 빌드에 쓴 Python의 LICENSE.txt와, 거기에 빠진 외부 소프트웨어(expat, libmpdec,
# mimalloc, HACL* 등)의 고지.
datas += [(str(path), f"{LICENSES}/python") for path in python_license_files()]
for name in ("cpython-3.13.18-license.rst", "hacl-star-MIT.txt"):
    datas.append((str(PACKAGING / "licenses" / name), f"{LICENSES}/python"))

a = Analysis(
    [str(PACKAGING / "launcher.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    # --self-test가 앱 모듈을 모두 import해 보므로, 동적으로만 쓰이는 모듈도 빠짐없이 넣는다.
    # 앱이 아직 import하지 않는 런타임 패키지도 미리 넣는다(REQUIRED_MODULES).
    hiddenimports=collect_submodules(PACKAGE) + REQUIRED_MODULES,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # 앱이 쓰지 않는 개발·빌드 전용 패키지가 PyInstaller의 처리에 끌려 들어오지 않게 한다.
    # PySide6.QtNetwork는 넣는다(로컬 소켓. 위의 머리글). TLS 플러그인과 OpenSSL은 아래에서 뺀다.
    excludes=[
        "setuptools",
        "_distutils_hack",
        "pkg_resources",
        "packaging",
        "_pytest",
        "pytest",
        "pytestqt",
        "pygments",
    ],
    # LGPL-3.0 4(d)(1): PySide6·shiboken6의 Python 부분도 exe(PYZ) 밖 .py로 두어 바꿀 수 있게 한다.
    module_collection_mode={"PySide6": "py", "shiboken6": "py"},
    noarchive=False,
    optimize=0,
)

a.binaries = without_software_opengl(a.binaries)
# QtNetwork 훅이 더하는 Qt의 TLS 플러그인과 OpenSSL을 뺀다(M1 명세 3.8.1). PATH에서 찾은 OpenSSL이
# 아래 "Python·패키지 밖의 바이너리" 검사에 걸리기 전에 뺀다.
a.binaries, qt_openssl_names = without_qt_tls(a.binaries)

if sys.platform == "win32":
    roots = [sys.base_prefix, sys.prefix, *sysconfig.get_paths().values(), str(ROOT)]
    foreign = binaries_outside(a.binaries, roots)
    if foreign:
        raise SystemExit("Python·패키지 밖에서 가져온 바이너리가 있습니다: " + ", ".join(foreign))

gpl_only = sorted(
    dest
    for dest, _source, _kind in (*a.binaries, *a.datas)
    if dest.replace("\\", "/").startswith("PySide6/") and GPL_ONLY_QT_BINARY.search(Path(dest).name)
)
if gpl_only:
    raise SystemExit("GPL 전용 Qt 바이너리가 번들에 들어갔습니다:\n  " + "\n  ".join(gpl_only))

dev_only = foreign_modules(
    (module_name for module_name, _source, _kind in a.pure),
    importlib.metadata.packages_distributions(),
    runtime_closure() | {APP_NAME},
)
if dev_only:
    raise SystemExit("개발·빌드 전용 패키지가 번들에 들어갔습니다: " + ", ".join(dev_only))

bundled_modules = {module_name for module_name, _source, _kind in a.pure}
absent = [name for name in REQUIRED_MODULES if name not in bundled_modules]
if absent:
    raise SystemExit("미리 넣은 모듈이 번들에 없습니다: " + ", ".join(absent))

packages = third_party_licenses(
    bundled_distributions((*a.pure, *a.binaries), importlib.metadata.packages_distributions())
)

pyz = PYZ(a.pure)

# 앱(`coin-report-trader`)과 지우기 파일(`uninstall`)이 같은 스크립트(`launcher.py`)와 같은 판 정보를
# 쓴다. 어느 쪽인지는 실행 파일 이름으로 고른다(지우기 명세 3.7).
exe_options = dict(
    exclude_binaries=True,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=version_resource(VERSION_FIELDS) if sys.platform == "win32" else None,
)
exe = EXE(pyz, a.scripts, [], name="coin-report-trader", **exe_options)
uninstall_exe = EXE(pyz, a.scripts, [], name="uninstall", **exe_options)
coll = COLLECT(
    exe,
    uninstall_exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="coin-report-trader",
)


# COLLECT가 폴더를 만든 뒤에 고지와 목록을 쓴다.
dist_dir = Path(coll.name)
contents = dist_dir / (exe.contents_directory or ".")

# 빌드한 번들에 Qt의 TLS 플러그인과 QtNetwork 훅이 모은 OpenSSL이 없는지 본다(M1 명세 3.8.1).
# 번들 경로(`_internal` 안의 상대 경로)로 보아야 PySide6 아래의 plugins/tls를 가린다.
qt_tls_left = qt_tls_left_in(contents, qt_openssl_names)
if qt_tls_left:
    raise SystemExit("Qt의 TLS 플러그인이나 OpenSSL이 번들에 남았습니다:\n  " + "\n  ".join(qt_tls_left))

# 지우기 파일이 앱 exe 옆에 있고 같은 `_internal`을 쓰는지 본다(지우기 명세 3.7). 없으면 빌드를 멈춘다.
for _name in (APP_NAME, UNINSTALL_NAME):
    if not (dist_dir / f"{_name}{EXE_SUFFIX}").is_file():
        raise SystemExit(f"{_name}{EXE_SUFFIX}가 {dist_dir.name} 폴더에 없습니다.")
if not contents.is_dir() or contents == dist_dir:
    raise SystemExit("두 exe가 함께 쓸 _internal 폴더가 없습니다.")

# 빌드한 exe의 판 정보를 다시 읽어 본다(M1 명세 3.15). 다르거나 읽지 못하면 빌드를 멈춘다.
if sys.platform == "win32":
    version_problems = [
        f"{_name}: {problem}"
        for _name in (APP_NAME, UNINSTALL_NAME)
        for problem in version_info_problems(dist_dir / f"{_name}.exe", VERSION_FIELDS)
    ]
    if version_problems:
        raise SystemExit("exe의 판 정보가 다릅니다:\n  " + "\n  ".join(version_problems))
    # Windows의 표준 출력은 한글을 쓰지 못할 수 있으므로(위 components.txt) ASCII로 찍는다.
    print(f"version info: {VERSION_FIELDS['strings']['ProductVersion']} ok", flush=True)
pyside_version = importlib.metadata.version("PySide6-Essentials")

# 번들에 든 Python 패키지마다 제 라이선스 파일을 licenses/<이름>/에 둔다.
for _display, _version, _license, files, _url, folder in packages:
    (contents / folder).mkdir(parents=True, exist_ok=True)
    for path in files:
        shutil.copy2(path, contents / folder / path.name)

# LGPL-3.0 4(a): 사본마다 Qt를 LGPL로 쓴다는 고지를 exe 옆에 눈에 띄게 둔다.
# MPL-2.0 3.2(a): 실행 형태를 나눌 때 소스 코드를 얻는 길을 알린다(certifi의 인증서 묶음).
tokens = {
    VERSION_TOKEN: pyside_version,
    CERTIFI_VERSION_TOKEN: importlib.metadata.version("certifi"),
    CERTIFI_LICENSE_TOKEN: package_license_name("certifi") or "",
    CERTIFI_SOURCE_TOKEN: source_url("certifi") or "",
}
if not all(tokens.values()):
    raise SystemExit("NOTICE.txt를 채울 값을 메타데이터에서 찾지 못했습니다.")
notice = (PACKAGING / "NOTICE.txt").read_text(encoding="utf-8")
for token, value in tokens.items():
    notice = notice.replace(token, value)
if "@" in notice:
    raise SystemExit("NOTICE.txt에 채우지 못한 자리표시가 남았습니다.")
components = components_text(pyside_version, packages)
# 빌드 로그에서 번들에 든 구성 요소를 확인할 수 있게 그대로 찍는다. Windows의 표준 출력은 cp1252
# 같은 기본 인코딩이라 한글을 쓰지 못하므로 UTF-8 바이트로 쓴다.
log_text = "----- components.txt -----\n" + components + "----- components.txt 끝 -----\n"
sys.stdout.flush()
stdout_bytes = getattr(sys.stdout, "buffer", None)
if stdout_bytes is not None:
    stdout_bytes.write(log_text.encode("utf-8"))
    stdout_bytes.flush()
else:
    print(log_text.encode("ascii", "backslashreplace").decode("ascii"), end="", flush=True)
# Windows 메모장에서도 한글이 깨지지 않게 BOM을 붙이고 줄바꿈은 CRLF로 쓴다.
(dist_dir / "NOTICE.txt").write_text(notice, encoding="utf-8-sig", newline="\r\n")
(contents / LICENSES / "components.txt").write_text(components, encoding="utf-8-sig", newline="\r\n")

# NOTICE.txt가 가리키는 파일이 실제로 들어갔는지 확인한다.
missing = [
    relative
    for relative in (
        f"{LICENSES}/LGPL-3.0.txt",
        f"{LICENSES}/GPL-3.0.txt",
        f"{LICENSES}/components.txt",
        f"{LICENSES}/python",
        f"{LICENSES}/pyinstaller",
        "PySide6",
        "shiboken6",
        "certifi/cacert.pem",
        *(f"{folder}/{path.name}" for *_rest, files, _url, folder in packages for path in files),
    )
    if not (contents / relative).exists()
]
if missing:
    raise SystemExit("NOTICE.txt가 가리키는 파일이 번들에 없습니다: " + ", ".join(missing))

# 안내 문서(M2 명세 3.16): `docs/guide.md`를 exe 옆에 `guide.md`로 그대로 복사하고(글을 바꿔 쓰지 않는다),
# 복사한 파일이 있고 비지 않았으며 원본과 바이트가 같은지 본다. 다르거나 없으면 빌드를 멈춘다.
if not GUIDE_SOURCE.is_file():
    raise SystemExit("안내 문서 docs/guide.md가 없습니다.")
shutil.copyfile(GUIDE_SOURCE, dist_dir / GUIDE_NAME)
guide_problems = guide_copy_problems(GUIDE_SOURCE, dist_dir / GUIDE_NAME)
if guide_problems:
    raise SystemExit("안내 문서를 묶음에 넣지 못했습니다: " + ", ".join(guide_problems))

# 지우기 파일의 점검(지우기 명세 3.9). Windows에서 만든 `uninstall.exe`를 직접 켜서 `--self-test`와
# `--dry-run`이 0으로 끝나는지 본다. 둘 다 아무것도 지우지 않는다(`--run`과 인자 없는 실행은 부르지 않는다).
# 창 없는 exe는 표준 출력을 내지 않으므로 보관소 이름 여덟의 확인은 단위 시험(`test_plan_lists_names_and_touches_nothing`)이 맡는다.
if sys.platform == "win32":
    import subprocess

    for _flag in ("--self-test", "--dry-run"):
        try:
            _done = subprocess.run([str(dist_dir / f"{UNINSTALL_NAME}.exe"), _flag], timeout=180, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SystemExit(f"uninstall.exe {_flag}를 돌리지 못했습니다: {type(exc).__name__}") from exc
        if _done.returncode != 0:
            raise SystemExit(f"uninstall.exe {_flag}가 {_done.returncode}로 끝났습니다.")
        print(f"uninstall.exe {_flag}: ok", flush=True)
