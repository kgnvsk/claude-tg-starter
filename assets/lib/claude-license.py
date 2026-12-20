#!/usr/bin/env python3
"""Activate a Claude installation with a product-specific, private credential."""
from __future__ import annotations

import argparse
import copy
import fcntl
import io
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import stat
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

ENDPOINT = "https://kgnvsk.dev/api/novsky/redeem"
PROTOCOL = "installation-v1"
ETC = Path("/etc")
ROOT_UID = 0
ORDER = r"[A-Z0-9]{2,5}-[A-Za-z0-9_-]{8,58}"
PRODUCT = r"[a-z0-9][a-z0-9-]{0,50}"
ACCOUNT = r"[a-z][a-z0-9_-]{0,31}"
MISSING = ("Missing installation license. For a first installation or an older agent, "
           "provide the purchase key privately once and retry before stopping the service.")


class MissingLicense(ValueError):
    """The owner must supply the purchase key once."""


class _Forbidden(ValueError):
    """The service explicitly rejected the current credential with HTTP 403."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _post(payload):
    request = urllib.request.Request(ENDPOINT, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST")
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=25) as response:
            raw = response.read(16385)
        if len(raw) > 16384:
            raise ValueError
        return json.loads(raw)
    except urllib.error.HTTPError as error:
        reason = {
            402: "Payment has not been confirmed.",
            403: "Check the purchase or contact support about a revoked installation.",
            404: "Check the private purchase key or contact support.",
            409: "This installation conflicts with the purchase. Contact support.",
            429: "The service is busy. Retry shortly.",
        }.get(error.code, "Check the purchase and retry later.")
        refusal = _Forbidden if error.code == 403 else ValueError
        raise refusal("License activation refused. " + reason) from None
    except Exception:
        # Never surface response bodies or transport diagnostics with private inputs.
        raise ValueError("License activation could not be verified. Check connectivity and retry.") from None


def _license_directory(create):
    if os.geteuid() != ROOT_UID:
        raise ValueError("Installation license checks must run as root.")
    directory = ETC / "novsky/licenses"
    for path in (ETC, directory.parent, directory):
        if create and path != ETC:
            path.mkdir(mode=0o700 if path == directory else 0o755, exist_ok=True)
        try:
            info = path.lstat()
        except FileNotFoundError:
            raise MissingLicense(MISSING) from None
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != ROOT_UID or info.st_mode & 0o022
                or (path == directory and stat.S_IMODE(info.st_mode) != 0o700)):
            raise ValueError("Unsafe installation license directory.")
    return directory


def _read_license(path):
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        raise ValueError("Cannot safely open installation license.") from None
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(descriptor)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != ROOT_UID or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 160):
            raise ValueError("Unsafe installation license. Expected a private root file with mode 0600.")
        raw = stream.read(161)
    if not re.fullmatch((r"NVI1\." + ORDER + r"\.[0-9a-f]{64}\n?").encode(), raw):
        raise ValueError("Invalid installation license file.")
    return raw.decode("ascii").rstrip("\n")


def _stage(path, credential, directory_fd):
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".license-")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            os.fchmod(descriptor, 0o600)
            stream.write((credential + "\n").encode("ascii"))
            stream.flush()
            os.fsync(descriptor)
        os.replace(temporary, path)
        os.fsync(directory_fd)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _confirm(payload):
    result = _post(payload)
    if (not isinstance(result, dict) or result.get("ok") is not True or result.get("protocol") != PROTOCOL
            or result.get("slug") != payload["product"]
            or type(result.get("bound")) is not bool):
        raise ValueError("License activation returned an invalid installation confirmation.")
    safe = {name: result[name] for name in ("ok", "protocol", "slug", "bound")}
    if payload["download"]:
        url = result.get("url")
        expected = payload.get("kit", payload["product"]) + "-kit.zip"
        if (result.get("archiveName") != expected or not isinstance(result.get("title"), str)
                or not result["title"].strip() or not isinstance(result.get("sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", result["sha256"])
                or type(result.get("expiresAt")) is not int or result["expiresAt"] <= time.time()
                or not isinstance(url, str) or not url.startswith("https://kgnvsk.dev/api/novsky/download?")
                or not urlsplit(url).query or urlsplit(url).fragment):
            raise ValueError("License activation returned an invalid download grant.")
        safe.update({name: result[name] for name in ("url", "sha256", "archiveName", "title", "expiresAt")})
        if any(secret and secret in json.dumps(safe) for secret in (payload["installLicense"], payload.get("key"))):
            raise ValueError("License activation returned an unsafe download grant.")
    return safe


def activate_installation(*, key, product, user, download=False, kit=None):
    """One stable random credential per product and agent account."""
    if product == "starter" and download is False:
        return {"ok": True, "slug": "starter", "bound": False}
    if (not isinstance(user, str) or not re.fullmatch(ACCOUNT, user)
            or not isinstance(product, str) or not re.fullmatch(PRODUCT, product)
            or type(download) is not bool
            or (kit is not None and (not isinstance(kit, str) or not re.fullmatch(PRODUCT, kit)))):
        raise ValueError("Invalid installation license inputs.")
    if key is not None and (not isinstance(key, str) or (key and not re.fullmatch(ORDER + r"_[0-9a-f]{32}", key))):
        raise ValueError("Invalid purchase key. Check it privately and retry.")
    order = key.rsplit("_", 1)[0] if key else None
    directory = _license_directory(create=bool(key))
    path = directory / (product + "." + user + ".license")
    payload = {"protocol": PROTOCOL, "engine": "claude", "product": product, "download": download}
    if kit is not None:
        payload["kit"] = kit
    # Serialize read, request and promotion. Never replace a working credential on a failed order change.
    directory_fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(directory_fd, fcntl.LOCK_EX)
        active = _read_license(path)
        if active and (not order or active.split(".")[1] == order):
            try:
                return _confirm({**payload, "installLicense": active})
            except _Forbidden:
                # A released binding can be reauthorized explicitly with its own purchase key.
                # Never look up a fallback key after a refusal or rotate the installation credential.
                if not key:
                    raise
                return _confirm({**payload, "installLicense": active, "key": key})
        if not order:
            raise MissingLicense(MISSING)
        # A lost response must retry with exactly the credential the store may already have accepted.
        pending = path.with_name(path.name + "." + order + ".pending")
        credential = _read_license(pending)
        if credential is None:
            credential = "NVI1." + order + "." + secrets.token_hex(32)
            _stage(pending, credential, directory_fd)
        elif credential.split(".")[1] != order:
            raise ValueError("Pending installation license does not match the purchase.")
        result = _confirm({**payload, "key": key, "installLicense": credential})
        os.replace(pending, path)
        os.fsync(directory_fd)
        return result
    finally:
        os.close(directory_fd)


def private_path(path):
    path = Path(path).absolute()
    if ".." in path.parts or any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ValueError("Unsafe installation input path.")
    return path


def _open_env(path):
    # The Telegram channel lives below a user-writable home. Pin each directory while opening its child.
    path = private_path(path)
    parent = os.open(path.anchor, os.O_DIRECTORY | os.O_RDONLY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        return os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    finally:
        os.close(parent)


def saved_values(path, *, trusted=False):
    """Desktop-only reader for local identity checks. Activation never calls this function."""
    names = {"TELEGRAM_BOT_TOKEN"}
    if trusted:
        names.add("NOVSKY_LICENSE_KEY")
    return _read_values(path, names, trusted=trusted)


def _read_values(path, names, *, trusted):
    if path is None:
        return {}
    result = {}
    try:
        descriptor = _open_env(path)
        with os.fdopen(descriptor, encoding="utf-8") as stream:
            info = os.fstat(descriptor)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1024 * 1024
                    or (trusted and (info.st_uid != ROOT_UID or stat.S_IMODE(info.st_mode) != 0o600))):
                raise ValueError
            for line in stream:
                name, separator, raw = line.partition("=")
                if not separator or name not in names:
                    continue
                if name in result or raw.startswith("$'"):
                    raise ValueError
                values = shlex.split(raw, comments=True)
                if len(values) > 1:
                    raise ValueError
                result[name] = values[0] if values else ""
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise ValueError("License activation could not read private installation inputs.") from None
    return result


def activate_saved_installation(*, key, product, user, download=False, kit=None, saved_env=None):
    """Use a pre-migration key only if the caller and this installation have no credential."""
    options = dict(product=product, user=user, download=download, kit=kit)
    try:
        return activate_installation(key=key, **options)
    except MissingLicense:
        legacy = _read_values(saved_env, {"NOVSKY_LICENSE_KEY"}, trusted=True).get("NOVSKY_LICENSE_KEY")
        if not legacy:
            raise
    return activate_installation(key=legacy, **options)


def _scrub_archive(archive, env_member):
    with tarfile.open(archive, "r:gz") as source:
        members = source.getmembers()
        if not any(member.name == env_member and member.isreg()
                   and b"\nNOVSKY_LICENSE_KEY=" in b"\n" + source.extractfile(member).read()
                   for member in members):
            return False
        before = archive.lstat()
        descriptor, temporary = tempfile.mkstemp(prefix=archive.name + ".", dir=archive.parent)
        try:
            with os.fdopen(descriptor, "wb") as raw:
                with tarfile.open(fileobj=raw, mode="w:gz") as target:
                    for member in members:
                        if member.isreg() and member.name == env_member:
                            content = b"".join(line for line in source.extractfile(member)
                                               if not line.startswith(b"NOVSKY_LICENSE_KEY="))
                            member = copy.copy(member)
                            member.size = len(content)
                            target.addfile(member, io.BytesIO(content))
                        else:
                            target.addfile(member, source.extractfile(member) if member.isreg() else None)
                raw.flush()
                os.fsync(raw.fileno())
            os.chown(temporary, before.st_uid, before.st_gid)
            os.chmod(temporary, stat.S_IMODE(before.st_mode))
            os.replace(temporary, archive)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return True


def scrub_backups(user, backups=Path("/root/backups")):
    """Remove obsolete purchase keys from this Claude agent's own-kit backups only."""
    if not re.fullmatch(ACCOUNT, user):
        raise ValueError("Invalid agent account.")
    backups = private_path(backups)
    marker = backups / (".novsky-claude-license-scrubbed-" + user)
    if not backups.is_dir() or marker.exists() or marker.is_symlink():
        return 0
    names = re.compile("novsky-before-own-kit-" + re.escape(user) + r"-[0-9TZ]+\.tar\.gz")
    env_member = "etc/claude-tg-starter/" + ("agent.env" if user == "claude" else "agent-" + user + ".env")
    rewritten = sum(_scrub_archive(archive, env_member) for archive in sorted(backups.iterdir())
                    if names.fullmatch(archive.name) and not archive.is_symlink() and archive.is_file())
    os.close(os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
    return rewritten


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product")
    parser.add_argument("--saved-env", type=Path)
    parser.add_argument("--scrub-backups", metavar="USER")
    args = parser.parse_args()
    if args.scrub_backups:
        print(json.dumps({"rewritten": scrub_backups(args.scrub_backups)}))
        return
    product = args.product
    if product is None:
        try:
            product = json.loads((Path(__file__).resolve().parents[1] / "product/runtime.json").read_text())["productId"]
        except (OSError, ValueError, KeyError, TypeError):
            raise ValueError("License activation could not read the kit product.") from None
    if product == "starter":
        return
    result = activate_saved_installation(key=os.environ.get("NOVSKY_LICENSE_KEY"),
                                         product=product, user=os.environ.get("AGENT_USER", "claude"),
                                         saved_env=args.saved_env)
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    except Exception:
        print("License activation failed. Check the private installation files and retry.", file=sys.stderr)
        sys.exit(1)
