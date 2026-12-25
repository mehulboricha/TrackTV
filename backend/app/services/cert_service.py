import base64
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import logging
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

logger = logging.getLogger(__name__)

CA_VALIDITY_DAYS = 3650
LEAF_VALIDITY_DAYS = 395  # Strictly <= 398 days for Apple iOS/macOS trust requirements
RENEW_THRESHOLD_DAYS = 30


def normalize_san_entries(raw_entries: list[str]) -> list[str]:
    """Normalize user-entered URLs, hostnames, and IPs into clean SAN values."""
    cleaned: list[str] = []
    seen: set[str] = set()

    def _add(val: str) -> None:
        v = val.strip().lower()
        if v and v not in seen:
            seen.add(v)
            cleaned.append(v)

    for entry in raw_entries:
        raw = entry.strip()
        if not raw:
            continue
        if "://" in raw:
            parsed = urlparse(raw)
            host = parsed.hostname or ""
        else:
            # Strip optional /path and :port (preserving bare IPv6 if bracketed or raw)
            no_path = raw.split("/", 1)[0]
            try:
                ipaddress.ip_address(no_path)
                host = no_path
            except ValueError:
                if no_path.startswith("[") and "]" in no_path:
                    host = no_path[1 : no_path.index("]")]
                elif ":" in no_path and no_path.count(":") == 1:
                    host = no_path.split(":", 1)[0]
                else:
                    host = no_path
        if host:
            _add(host)

    _add("localhost")
    _add("127.0.0.1")
    return cleaned


def _cert_paths(certs_dir: Path) -> tuple[Path, Path, Path, Path, Path]:
    return (
        certs_dir / "ca.crt",
        certs_dir / "ca.key",
        certs_dir / "server.crt",
        certs_dir / "server.key",
        certs_dir / "sans.json",
    )


def _write_private_key(path: Path, key: ec.EllipticCurvePrivateKey) -> None:
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    tmp = path.with_suffix(".key.tmp")
    tmp.write_bytes(pem)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _write_cert(path: Path, cert: x509.Certificate) -> None:
    tmp = path.with_suffix(".crt.tmp")
    tmp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    tmp.replace(path)


def ensure_root_ca(certs_dir: Path, rotate: bool = False) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    certs_dir.mkdir(parents=True, exist_ok=True)
    ca_crt_path, ca_key_path, _, _, _ = _cert_paths(certs_dir)

    if not rotate and ca_crt_path.exists() and ca_key_path.exists():
        ca_cert = x509.load_pem_x509_certificate(ca_crt_path.read_bytes())
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
        if isinstance(ca_key, ec.EllipticCurvePrivateKey):
            return ca_cert, ca_key

    ca_key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TrackTV Self-Hosted"),
            x509.NameAttribute(NameOID.COMMON_NAME, "TrackTV Local Root CA"),
        ]
    )
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=CA_VALIDITY_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_cert_sign=True,
                crl_sign=True,
                key_encipherment=False,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    _write_private_key(ca_key_path, ca_key)
    _write_cert(ca_crt_path, ca_cert)
    return ca_cert, ca_key


def generate_server_cert(certs_dir: Path, raw_hosts: list[str], rotate_ca: bool = False) -> list[str]:
    sans = normalize_san_entries(raw_hosts)
    ca_cert, ca_key = ensure_root_ca(certs_dir, rotate=rotate_ca)
    _, _, srv_crt_path, srv_key_path, sans_path = _cert_paths(certs_dir)

    srv_key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    primary_cn = next((s for s in sans if s not in ("localhost", "127.0.0.1")), "localhost")

    san_objs: list[x509.GeneralName] = []
    for entry in sans:
        try:
            san_objs.append(x509.IPAddress(ipaddress.ip_address(entry)))
        except ValueError:
            san_objs.append(x509.DNSName(entry))

    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TrackTV Self-Hosted"),
            x509.NameAttribute(NameOID.COMMON_NAME, primary_cn),
        ]
    )
    srv_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(srv_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=LEAF_VALIDITY_DAYS))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=True,
                key_cert_sign=False,
                crl_sign=False,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName(san_objs), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(srv_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    _write_private_key(srv_key_path, srv_key)
    _write_cert(srv_crt_path, srv_cert)
    sans_path.write_text(json.dumps(sans))
    return sans


def maybe_renew_leaf_cert(certs_dir: Path) -> bool:
    """Quietly re-sign the 395-day leaf cert with existing Root CA if < 30 days remain."""
    ca_crt_path, ca_key_path, srv_crt_path, _, sans_path = _cert_paths(certs_dir)
    if not (ca_crt_path.exists() and ca_key_path.exists() and srv_crt_path.exists()):
        return False
    try:
        srv_cert = x509.load_pem_x509_certificate(srv_crt_path.read_bytes())
        remaining = srv_cert.not_valid_after_utc - datetime.now(timezone.utc)
        if remaining >= timedelta(days=RENEW_THRESHOLD_DAYS):
            return False
        sans = json.loads(sans_path.read_text()) if sans_path.exists() else []
        generate_server_cert(certs_dir, sans, rotate_ca=False)
        logger.info("Auto-renewed TrackTV HTTPS leaf certificate")
        return True
    except Exception as exc:
        logger.warning("Leaf cert auto-renewal skipped: %s", exc)
        return False


def _format_fp(cert: x509.Certificate) -> str:
    raw = cert.fingerprint(hashes.SHA256()).hex().upper()
    return ":".join(raw[i : i + 2] for i in range(0, len(raw), 2))


def get_cert_status(certs_dir: Path, https_active: bool, https_port: int) -> dict[str, Any]:
    ca_crt_path, _, srv_crt_path, _, sans_path = _cert_paths(certs_dir)
    ca_exists = ca_crt_path.exists()
    srv_exists = srv_crt_path.exists()
    sans: list[str] = []
    if sans_path.exists():
        try:
            sans = json.loads(sans_path.read_text())
        except Exception:
            sans = []

    ca_fp = None
    ca_exp = None
    if ca_exists:
        try:
            ca_cert = x509.load_pem_x509_certificate(ca_crt_path.read_bytes())
            ca_fp = _format_fp(ca_cert)
            ca_exp = ca_cert.not_valid_after_utc
        except Exception:
            pass

    srv_fp = None
    srv_exp = None
    if srv_exists:
        try:
            srv_cert = x509.load_pem_x509_certificate(srv_crt_path.read_bytes())
            srv_fp = _format_fp(srv_cert)
            srv_exp = srv_cert.not_valid_after_utc
        except Exception:
            pass

    return {
        "ca_exists": ca_exists,
        "server_exists": srv_exists,
        "https_active": https_active,
        "https_port": https_port,
        "sans": sans,
        "fingerprint_sha256": srv_fp,
        "expires_at": srv_exp,
        "ca_fingerprint_sha256": ca_fp,
        "ca_expires_at": ca_exp,
    }


def build_apple_mobileconfig(certs_dir: Path) -> bytes:
    """Build an Apple iOS/iPadOS/macOS .mobileconfig profile embedding the Root CA."""
    ca_crt_path, _, _, _, _ = _cert_paths(certs_dir)
    ca_cert = x509.load_pem_x509_certificate(ca_crt_path.read_bytes())
    der_b64 = base64.b64encode(ca_cert.public_bytes(serialization.Encoding.DER)).decode("ascii")
    outer_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, "tracktv.local.mobileconfig")).upper()
    inner_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, "tracktv.local.rootca")).upper()
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>PayloadContent</key>
  <array>
    <dict>
      <key>PayloadCertificateFileName</key>
      <string>tracktv-ca.cer</string>
      <key>PayloadContent</key>
      <data>{der_b64}</data>
      <key>PayloadDescription</key>
      <string>Installs the TrackTV Local Root CA for HTTPS access on your LAN.</string>
      <key>PayloadDisplayName</key>
      <string>TrackTV Local Root CA</string>
      <key>PayloadIdentifier</key>
      <string>app.tracktv.rootca.{inner_uuid}</string>
      <key>PayloadType</key>
      <string>com.apple.security.root</string>
      <key>PayloadUUID</key>
      <string>{inner_uuid}</string>
      <key>PayloadVersion</key>
      <integer>1</integer>
    </dict>
  </array>
  <key>PayloadDescription</key>
  <string>Trusts your self-hosted TrackTV server over HTTPS (port 4568).</string>
  <key>PayloadDisplayName</key>
  <string>TrackTV Local HTTPS</string>
  <key>PayloadIdentifier</key>
  <string>app.tracktv.profile.{outer_uuid}</string>
  <key>PayloadOrganization</key>
  <string>TrackTV</string>
  <key>PayloadRemovalDisallowed</key>
  <false/>
  <key>PayloadType</key>
  <string>Configuration</string>
  <key>PayloadUUID</key>
  <string>{outer_uuid}</string>
  <key>PayloadVersion</key>
  <integer>1</integer>
</dict>
</plist>
"""
    return xml.encode("utf-8")
