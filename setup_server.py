#!/usr/bin/env python3
"""Install or update the latest supported official Modrinth server release."""

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PurePosixPath
from typing import Any


ROOT = Path(__file__).resolve().parent
SERVER_DIR = ROOT / "server"
RUNTIME_DIR = ROOT / ".runtime"
JAVA_HOME = RUNTIME_DIR / "java"
JAVA_EXECUTABLE = JAVA_HOME / "bin" / "java"
SUPPORTED_MINECRAFT_VERSION = "1.21.1"
PROJECT_VERSIONS_URL = "https://api.modrinth.com/v2/project/cobbleverse/version"
FABRIC_LOADERS_URL = "https://meta.fabricmc.net/v2/versions/loader"
FABRIC_INSTALLERS_URL = "https://meta.fabricmc.net/v2/versions/installer"
ADOPTIUM_ASSET_URL = "https://api.adoptium.net/v3/assets/latest/21/hotspot"
USER_AGENT = "CobbleverseServerSetup/1.0 (Modrinth pack installer)"
BUFFER_SIZE = 1024 * 1024


class SetupError(RuntimeError):
    pass


def request_bytes(url: str, *, timeout: int = 60) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SetupError(f"Nem sikerült letölteni: {url}\n{exc}") from exc


def get_latest_pack() -> tuple[dict[str, Any], dict[str, Any]]:
    versions = json.loads(request_bytes(PROJECT_VERSIONS_URL))
    matches = [
        version
        for version in versions
        if "fabric" in version.get("loaders", [])
        and version.get("version_type") == "release"
    ]
    if not matches:
        raise SetupError(
            "Nem található stabil Fabric Cobbleverse release a Modrinthön."
        )
    try:
        version = max(
            matches,
            key=lambda item: datetime.fromisoformat(item["date_published"].replace("Z", "+00:00")),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise SetupError("A Modrinth release dátuma hiányzik vagy érvénytelen.") from exc
    if SUPPORTED_MINECRAFT_VERSION not in version.get("game_versions", []):
        raise SetupError(
            f"A legújabb release Minecraft-verziója nem támogatott: "
            f"{', '.join(version.get('game_versions', []))}. "
            f"Ez a telepítő jelenleg csak {SUPPORTED_MINECRAFT_VERSION}-et támogat."
        )
    files = version.get("files", [])
    pack_file = next((item for item in files if item.get("primary")), None)
    if pack_file is None:
        raise SetupError(
            f"A Modrinth nem adott meg elsődleges modpack fájlt ehhez: {version.get('version_number')}."
        )
    return version, pack_file


def check_java() -> None:
    try:
        result = subprocess.run(
            [str(JAVA_EXECUTABLE), "-version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SetupError("A projektben lévő portable Java 21 runtime nem indítható el.") from exc
    output = result.stderr + result.stdout
    match = re.search(r'version "(?:1\.)?(\d+)', output)
    if result.returncode != 0 or match is None or int(match.group(1)) != 21:
        raise SetupError(
            "A portable Java runtime nem megfelelő ehhez a Minecraft 1.21.1-es modpackhoz. "
            "Java 21 szükséges:\n"
            + (output.strip() or "nem olvasható")
        )


def install_java() -> None:
    architecture = {"x86_64": "x64", "aarch64": "aarch64"}.get(platform.machine())
    if architecture is None:
        raise SetupError(f"Nem támogatott Linux architektúra a portable Java runtime-hoz: {platform.machine()}")

    url = f"{ADOPTIUM_ASSET_URL}?architecture={architecture}&image_type=jre&os=linux&vendor=eclipse"
    assets = json.loads(request_bytes(url))
    if not assets:
        raise SetupError(f"Az Adoptium nem adott ki Java 21 JRE-t ehhez az architektúrához: {architecture}.")
    package = assets[0].get("binary", {}).get("package", {})
    download_url = package.get("link")
    checksum = package.get("checksum")
    if not download_url or not checksum or not re.fullmatch(r"[0-9a-fA-F]{64}", checksum):
        raise SetupError("Az Adoptium Java 21 csomagja nem tartalmaz érvényes SHA-256 ellenőrzőösszeget.")

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".java-install-", dir=RUNTIME_DIR) as temporary:
        work = Path(temporary)
        archive_path = work / "java.tar.gz"
        print("Portable Eclipse Temurin Java 21 letöltése...")
        download_verified(download_url, archive_path, {"sha256": checksum}, package.get("size"))
        extracted = work / "extracted"
        extracted.mkdir()
        try:
            with tarfile.open(archive_path, "r:gz") as archive:
                archive.extractall(extracted, filter="data")
        except (tarfile.TarError, OSError) as exc:
            raise SetupError(f"A portable Java archívum kibontása sikertelen: {exc}") from exc

        candidates = list(extracted.rglob("bin/java"))
        if len(candidates) != 1:
            raise SetupError("A portable Java archívumban nem található egyértelmű Java futtatható fájl.")
        java_home = candidates[0].parent.parent
        if JAVA_HOME.exists():
            raise SetupError(
                f"A portable Java célkönyvtár már létezik, de nem használható: {JAVA_HOME}. "
                "Vizsgáld meg, majd távolítsd el vagy helyezd át kézzel."
            )
        java_home.rename(JAVA_HOME)

    check_java()
    print("Portable Java 21 telepítve a projekt .runtime/java könyvtárába.")


def download_verified(url: str, target: Path, hashes: dict[str, str], expected_size: int | None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digesters = {
        name: hashlib.new(name)
        for name in ("sha512", "sha1", "sha256")
        if hashes.get(name)
    }
    size = 0
    try:
        with urllib.request.urlopen(request, timeout=120) as response, target.open("wb") as output:
            while chunk := response.read(BUFFER_SIZE):
                output.write(chunk)
                size += len(chunk)
                for digester in digesters.values():
                    digester.update(chunk)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        target.unlink(missing_ok=True)
        raise SetupError(f"Letöltési hiba: {url}\n{exc}") from exc

    if expected_size is not None and size != expected_size:
        target.unlink(missing_ok=True)
        raise SetupError(f"Hibás fájlméret: {target.name} ({size} byte, várt: {expected_size}).")
    for name, digester in digesters.items():
        if digester.hexdigest().lower() != hashes[name].lower():
            target.unlink(missing_ok=True)
            raise SetupError(f"Az ellenőrzőösszeg nem egyezik: {target.name} ({name}).")


def safe_relative_path(raw_path: str) -> PurePosixPath:
    path = PurePosixPath(raw_path)
    if (
        not raw_path
        or "\\" in raw_path
        or path.is_absolute()
        or any(part in ("", ".", "..") for part in path.parts)
        or (path.parts and re.match(r"^[A-Za-z]:", path.parts[0]))
    ):
        raise SetupError(f"Nem biztonságos fájlútvonal a modpackben: {raw_path!r}")
    return path


def extract_overrides(archive: zipfile.ZipFile, destination: Path) -> None:
    for item in archive.infolist():
        prefix = next(
            (name for name in ("overrides/", "server-overrides/") if item.filename.startswith(name)),
            None,
        )
        if prefix is None or item.is_dir():
            continue
        relative = safe_relative_path(item.filename[len(prefix) :])
        output_path = destination.joinpath(*relative.parts)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(item) as source, output_path.open("wb") as output:
            shutil.copyfileobj(source, output)


def install_mod_files(index: dict[str, Any], destination: Path) -> None:
    files = []
    for entry in index.get("files", []):
        relative = safe_relative_path(entry.get("path", ""))
        downloads = entry.get("downloads", [])
        hashes = entry.get("hashes", {})
        if not downloads or not (hashes.get("sha512") or hashes.get("sha1")):
            raise SetupError(f"Hiányos modrinth.index.json bejegyzés: {entry.get('path', '(ismeretlen)')}")
        files.append(
            (
                downloads[0],
                destination.joinpath(*relative.parts),
                hashes,
                entry.get("fileSize"),
            )
        )

    print(f"{len(files)} modpack-fájl letöltése és ellenőrzése...")
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(download_verified, url, path, hashes, size): path
            for url, path, hashes, size in files
        }
        for number, future in enumerate(as_completed(futures), start=1):
            future.result()
            if number % 10 == 0 or number == len(futures):
                print(f"  {number}/{len(futures)} fájl kész")


def get_latest_fabric_loader(minecraft: str) -> str:
    versions = json.loads(request_bytes(f"{FABRIC_LOADERS_URL}/{minecraft}"))
    latest = next(
        (
            item.get("loader", {}).get("version")
            for item in versions
            if item.get("loader", {}).get("stable") and item.get("loader", {}).get("version")
        ),
        None,
    )
    if latest is None:
        raise SetupError(f"Nem sikerült stabil Fabric Loadert találni Minecraft {minecraft} verzióhoz.")
    return latest


def install_fabric(index: dict[str, Any], destination: Path, loader: str | None = None) -> None:
    dependencies = index.get("dependencies", {})
    minecraft = dependencies.get("minecraft")
    pinned_loader = dependencies.get("fabric-loader")
    if not minecraft or not pinned_loader:
        raise SetupError("A modpack index nem tartalmaz Minecraft- és Fabric-loader-verziót.")

    installers = json.loads(request_bytes(FABRIC_INSTALLERS_URL))
    installer = next((item for item in installers if item.get("stable")), None)
    if installer is None or not installer.get("version"):
        raise SetupError("Nem sikerült stabil Fabric installert találni.")

    loader = loader or get_latest_fabric_loader(minecraft)
    print(
        f"Fabric Loader {loader} telepítése Minecraft {minecraft} verzióhoz "
        f"(a modpack rögzített verziója: {pinned_loader})..."
    )
    installer_path = destination / ".fabric-installer.jar"
    installer_version = installer["version"]
    installer_url = (
        "https://maven.fabricmc.net/net/fabricmc/fabric-installer/"
        f"{installer_version}/fabric-installer-{installer_version}.jar"
    )
    download_verified(installer_url, installer_path, {}, None)
    try:
        subprocess.run(
            [
                str(JAVA_EXECUTABLE),
                "-jar",
                str(installer_path),
                "server",
                "-mcversion",
                minecraft,
                "-loader",
                loader,
                "-downloadMinecraft",
            ],
            cwd=destination,
            check=True,
            timeout=600,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise SetupError(f"A Fabric szerver telepítése sikertelen: {exc}") from exc
    finally:
        installer_path.unlink(missing_ok=True)


SERVER_PROPERTY_DEFAULTS = {
    "allow-flight": "true",
    "max-players": "5",
    "online-mode": "true",
    "simulation-distance": "4",
    "view-distance": "6",
    "white-list": "true",
}


def tune_server_properties(path: Path) -> None:
    existing = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    result: list[str] = []
    remaining = dict(SERVER_PROPERTY_DEFAULTS)
    for line in existing:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else ""
        if key in remaining:
            result.append(f"{key}={remaining.pop(key)}")
        else:
            result.append(line)
    result.extend(f"{key}={value}" for key, value in remaining.items())
    path.write_text("\n".join(result) + "\n", encoding="utf-8")


def installed_release() -> tuple[str, str | None] | None:
    if not SERVER_DIR.exists() and not SERVER_DIR.is_symlink():
        return None
    if SERVER_DIR.is_symlink() or not SERVER_DIR.is_dir():
        raise SetupError(f"A szerverkönyvtár nem normál könyvtár, ezért nem frissíthető biztonságosan: {SERVER_DIR}")

    marker = SERVER_DIR / "cobbleverse-version.txt"
    if not marker.is_file():
        raise SetupError(
            f"A meglévő {SERVER_DIR} könyvtár nem tartalmaz telepítő-verziójelölőt. "
            "A biztonságos frissítéshez előbb készíts mentést, majd helyezd át ezt a könyvtárat."
        )
    values = {}
    for line in marker.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition(":")
        if separator:
            values[key.strip()] = value.strip()
    version_id = values.get("Modrinth version ID")
    if not version_id:
        raise SetupError(f"Érvénytelen Cobbleverse verziójelölő: {marker}")
    return version_id, values.get("Fabric Loader version")


def remove_path(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        path.unlink(missing_ok=True)
    else:
        shutil.rmtree(path)


def merge_directory(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for item in source.rglob("*"):
        target = destination / item.relative_to(source)
        if item.is_symlink():
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() or target.is_symlink():
                remove_path(target)
            target.symlink_to(item.readlink(), target_is_directory=item.is_dir())
        elif item.is_dir():
            if target.is_symlink() or (target.exists() and not target.is_dir()):
                remove_path(target)
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_symlink() or target.is_dir():
                remove_path(target)
            shutil.copy2(item, target)


def preserve_server_state(source: Path, destination: Path) -> None:
    for filename in (
        "server.properties",
        "eula.txt",
        "whitelist.json",
        "ops.json",
        "banned-ips.json",
        "banned-players.json",
        "server-icon.png",
    ):
        existing = source / filename
        if existing.is_file():
            shutil.copy2(existing, destination / filename)

    for dirname in ("config", "datapacks"):
        existing = source / dirname
        if existing.is_dir():
            if existing.is_symlink():
                raise SetupError(f"A megőrzendő szerveradat szimbolikus hivatkozás: {existing}")
            merge_directory(existing, destination / dirname)

    level_name = "world"
    properties = source / "server.properties"
    if properties.is_file():
        for line in properties.read_text(encoding="utf-8").splitlines():
            if line.startswith("level-name="):
                level_name = line.partition("=")[2].strip() or "world"
                break

    world_path = safe_relative_path(level_name)
    world_paths = {world_path}
    for suffix in ("_nether", "_the_end"):
        world_paths.add(world_path.with_name(world_path.name + suffix))
    world_paths.update(
        PurePosixPath(item.name)
        for item in source.iterdir()
        if item.is_dir() and (item / "level.dat").is_file()
    )
    for relative in world_paths:
        old_world = source.joinpath(*relative.parts)
        if old_world.is_symlink():
            raise SetupError(f"A világ szimbolikus hivatkozás, ezért nem frissíthető biztonságosan: {old_world}")
        if old_world.is_dir():
            merge_directory(old_world, destination.joinpath(*relative.parts))


def deploy_server(staging: Path) -> Path | None:
    if not SERVER_DIR.exists():
        staging.rename(SERVER_DIR)
        return None

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = ROOT / f"server.backup-{timestamp}"
    counter = 1
    while backup.exists() or backup.is_symlink():
        backup = ROOT / f"server.backup-{timestamp}-{counter}"
        counter += 1

    SERVER_DIR.rename(backup)
    try:
        staging.rename(SERVER_DIR)
    except OSError as exc:
        try:
            backup.rename(SERVER_DIR)
        except OSError as restore_error:
            raise SetupError(
                f"A frissítés és a régi szerver visszaállítása is sikertelen. "
                f"A régi fájlok itt maradtak: {backup}\n{restore_error}"
            ) from exc
        raise SetupError(f"A frissítés sikertelen; a régi szervert visszaállítottam.\n{exc}") from exc
    return backup


def install() -> None:
    version, pack_file = get_latest_pack()
    version_number = version["version_number"]
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".cobbleverse-install-", dir=ROOT) as temporary:
        work = Path(temporary)
        archive_path = work / "pack.mrpack"
        print(f"COBBLEVERSE {version_number} letöltése ({pack_file.get('size', 0) // (1024 * 1024)} MB)...")
        download_verified(
            pack_file["url"],
            archive_path,
            pack_file.get("hashes", {}),
            pack_file.get("size"),
        )
        try:
            with zipfile.ZipFile(archive_path) as archive:
                try:
                    index = json.loads(archive.read("modrinth.index.json"))
                except (KeyError, json.JSONDecodeError) as exc:
                    raise SetupError("A letöltött fájl nem érvényes Modrinth modpack.") from exc
                if index.get("formatVersion") != 1:
                    raise SetupError(f"Nem támogatott Modrinth index formátum: {index.get('formatVersion')}")
        except zipfile.BadZipFile as exc:
            raise SetupError("A letöltött modpack sérült vagy nem ZIP fájl.") from exc

        dependencies = index.get("dependencies", {})
        minecraft = dependencies.get("minecraft")
        if minecraft != SUPPORTED_MINECRAFT_VERSION:
            raise SetupError(
                f"A legújabb release Minecraft {minecraft} verziót igényel; "
                f"ez a telepítő jelenleg csak {SUPPORTED_MINECRAFT_VERSION}-et támogat."
            )
        loader = get_latest_fabric_loader(minecraft)
        current = installed_release()
        if current == (version.get("id"), loader):
            print(f"A szerver már naprakész: COBBLEVERSE {version_number}, Fabric Loader {loader}.")
            return

        if JAVA_EXECUTABLE.is_file():
            check_java()
        elif JAVA_HOME.exists():
            raise SetupError(
                f"A portable Java célkönyvtár hiányos: {JAVA_HOME}. "
                "Vizsgáld meg, majd távolítsd el vagy helyezd át kézzel, és futtasd újra a telepítőt."
            )
        else:
            install_java()

        staging = work / "server"
        staging.mkdir()
        try:
            with zipfile.ZipFile(archive_path) as archive:
                extract_overrides(archive, staging)
        except zipfile.BadZipFile as exc:
            raise SetupError("A letöltött modpack sérült vagy nem ZIP fájl.") from exc

        install_mod_files(index, staging)
        install_fabric(index, staging, loader)
        tune_server_properties(staging / "server.properties")
        (staging / "eula.txt").write_text(
            "# Fogadd el a Minecraft EULA-t a szerver indítása előtt: https://aka.ms/MinecraftEULA\n"
            "eula=false\n",
            encoding="utf-8",
        )
        if current is not None:
            preserve_server_state(SERVER_DIR, staging)
        (staging / "cobbleverse-version.txt").write_text(
            f"COBBLEVERSE {version.get('version_number')}\n"
            f"Modrinth version ID: {version.get('id')}\n"
            f"Fabric Loader version: {loader}\n",
            encoding="utf-8",
        )
        backup = deploy_server(staging)

    action = "Frissítés" if backup is not None else "Telepítés"
    print(f"\n{action} kész: {SERVER_DIR}")
    if backup is not None:
        print(f"A korábbi szerver mentése: {backup}")
    print("Indítás: ./start.sh")


def main() -> int:
    try:
        install()
    except SetupError as exc:
        print(f"Hiba: {exc}", file=sys.stderr)
        return 1
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Hiba a telepítés során: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
