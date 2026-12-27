"""Finding the first copy of a page in the Internet Archive."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import quote

from .fetch import FetchError, Response, fetch

API = "https://archive.org/wayback/available"


def fetch_archived(
    url: str, *, timeout: float = 15, retries: int = 1
) -> tuple[Response, str, datetime]:
    """Return the oldest archived copy of ``url``, its address, and its age.

    This sends ``url`` to archive.org.
    """
    query = f"{API}?url={quote(url, safe='')}&timestamp=1996"
    reply = fetch(query, timeout=timeout, retries=retries)
    try:
        snapshot = json.loads(reply.body)["archived_snapshots"].get("closest") or {}
        stamp, address = snapshot.get("timestamp"), snapshot.get("url")
    except (ValueError, KeyError, AttributeError, TypeError) as error:
        raise FetchError("the Internet Archive gave no usable answer") from error
    if not stamp or not address:
        raise FetchError("not in the Internet Archive")
    taken = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    address = re.sub(r"^http:", "https:", address)
    # "id_" asks for the page as it was saved, without the archive's own markup.
    original = address.replace(f"/{stamp}/", f"/{stamp}id_/", 1)
    return fetch(original, timeout=timeout, retries=retries), address, taken
