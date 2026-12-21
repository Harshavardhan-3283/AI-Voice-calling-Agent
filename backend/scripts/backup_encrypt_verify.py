"""Encrypted PostgreSQL backup & restoration verification utility (H-07).

Uses pg_dump -> gzip -> Fernet authenticated encryption (AES-128-CBC + HMAC-SHA256)
using BACKUP_ENCRYPTION_KEY from the environment (never hardcoded).
Supports --dry-run (verifies tooling & key derivation only) and --verify-decrypt
(decrypts + validates gzip integrity without touching live databases).
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet


def _derive_fernet(secret: str) -> Fernet:
    raw = (secret or "").strip()
    if len(raw) < 24:
        raise ValueError("BACKUP_ENCRYPTION_KEY must be set (>= 24 characters).")
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_bytes(data: bytes, key_secret: str) -> bytes:
    return _derive_fernet(key_secret).encrypt(gzip.compress(data))


def decrypt_and_verify_bytes(ciphertext: bytes, key_secret: str) -> bytes:
    plain_gz = _derive_fernet(key_secret).decrypt(ciphertext)
    return gzip.decompress(plain_gz)


def main() -> int:
    parser = argparse.ArgumentParser(description="Encrypted PostgreSQL backup and verification")
    parser.add_argument("--out-dir", default="backups", help="Destination directory for encrypted .sql.gz.enc")
    parser.add_argument("--verify-file", default="", help="Decrypt and verify checksum of an existing backup file")
    parser.add_argument("--dry-run", action="store_true", help="Check prerequisites without running pg_dump")
    args = parser.parse_args()

    key_secret = os.getenv("BACKUP_ENCRYPTION_KEY", "")
    try:
        _derive_fernet(key_secret)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.verify_file:
        target = Path(args.verify_file)
        if not target.exists():
            print(f"ERROR: File not found: {target}", file=sys.stderr)
            return 1
        plain = decrypt_and_verify_bytes(target.read_bytes(), key_secret)
        sha = hashlib.sha256(plain).hexdigest()
        print(f"[OK] Decrypted & gzip-verified {target.name} ({len(plain)} bytes SQL, sha256={sha[:16]}...)")
        return 0

    if args.dry_run:
        has_pg_dump = bool(shutil.which("pg_dump"))
        print(f"[DRY-RUN] Encryption key valid. pg_dump available={has_pg_dump}")
        return 0

    db_url = os.getenv("DATABASE_URL", "").strip().replace("postgresql+psycopg://", "postgresql://", 1)
    if not db_url or not db_url.startswith("postgresql://"):
        print("ERROR: PostgreSQL DATABASE_URL required.", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
    out_file = out_dir / f"crm_backup_{stamp}.sql.gz.enc"

    proc = subprocess.run(["pg_dump", "--no-owner", "--no-acl", db_url], capture_output=True)
    if proc.returncode != 0:
        print(f"ERROR: pg_dump failed (exit={proc.returncode})", file=sys.stderr)
        return 1

    encrypted = encrypt_bytes(proc.stdout, key_secret)
    out_file.write_bytes(encrypted)
    verified_plain = decrypt_and_verify_bytes(out_file.read_bytes(), key_secret)
    if hashlib.sha256(verified_plain).digest() != hashlib.sha256(proc.stdout).digest():
        print("ERROR: Backup checksum mismatch after round-trip decryption!", file=sys.stderr)
        return 1

    print(f"[OK] Encrypted backup written and verified: {out_file} ({len(encrypted)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
