"""Database-level job locking for scheduled/queued backup operations.

Prevents concurrent duplicate jobs (backup creation, retention runs,
transfer processing) using short-lived lock rows. Locks expire so a
crashed worker never deadlocks the system.
"""
from __future__ import annotations

import os
import socket
from contextlib import contextmanager
from datetime import timedelta
from typing import Iterator

from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import BackupJobLock

DEFAULT_TTL_SECONDS = 15 * 60


class LockUnavailable(RuntimeError):
    """Another worker already holds the named lock."""


def _who() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


@contextmanager
def job_lock(name: str, *, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> Iterator[None]:
    """Acquire a named lock or raise ``LockUnavailable``.

    Expired locks are reclaimed automatically. The lock row is removed on
    exit so the next worker can proceed immediately.
    """
    now = timezone.now()
    expires = now + timedelta(seconds=ttl_seconds)
    try:
        with transaction.atomic():
            BackupJobLock.objects.create(
                name=name, locked_by=_who(), expires_at=expires,
            )
    except IntegrityError:
        # Lock row exists: reclaim it only when expired.
        with transaction.atomic():
            deleted, _ = BackupJobLock.objects.filter(
                name=name, expires_at__lt=now,
            ).delete()
            if not deleted:
                raise LockUnavailable(
                    f"Job '{name}' is already running elsewhere."
                ) from None
            BackupJobLock.objects.create(
                name=name, locked_by=_who(), expires_at=expires,
            )
    try:
        yield
    finally:
        BackupJobLock.objects.filter(name=name).delete()


def try_job_lock(name: str, *, ttl_seconds: int = DEFAULT_TTL_SECONDS):
    """Non-raising variant: yields True when the lock was acquired."""
    try:
        return job_lock(name, ttl_seconds=ttl_seconds)
    except LockUnavailable:
        return None
