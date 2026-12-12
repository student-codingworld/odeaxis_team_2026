"""Private media delivery helpers.

Private uploads (payment proofs, submissions, project attachments) must
never be reachable through a public ``/media/`` mapping. Views call
``protected_file_response`` after enforcing roles and ownership.
"""
import mimetypes
from pathlib import Path

from django.http import FileResponse, Http404
from django.utils.http import content_disposition_header


def protected_file_response(
    fieldfile, *, filename=None, public=False, inline=False
):
    """Stream a stored file with safe headers.

    Raises ``Http404`` when the file is missing or unreadable so callers
    do not leak whether an id exists without a backing file.
    """
    if not fieldfile:
        raise Http404("File is not available.")
    name = filename or Path(str(fieldfile.name)).name
    if not name:
        raise Http404("File is not available.")
    try:
        fieldfile.open("rb")
    except (FileNotFoundError, ValueError, OSError):
        raise Http404("File is not available.")
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    response = FileResponse(fieldfile, content_type=content_type)
    response["Content-Disposition"] = content_disposition_header(not inline, name)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=300" if public else "private, no-store"
    return response
