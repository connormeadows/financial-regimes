import hashlib
import json
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx


def download(client, url, **kwargs):
    for attempt in range(4):
        delay = 2**attempt
        try:
            response = client.get(url, **kwargs)
        except httpx.TransportError:
            if attempt == 3:
                raise ValueError(f"Network error downloading {url}") from None
        else:
            if response.status_code in (401, 403, 402):
                raise ValueError(f"{url}: check token and subscription permissions")
            if response.status_code not in (408, 429, 500, 502, 503, 504):
                response.raise_for_status()
                return response.content
            retry = response.headers.get("Retry-After")
            if retry:
                delay = (
                    int(retry)
                    if retry.isdigit()
                    else max(1, parsedate_to_datetime(retry).timestamp() - time.time())
                )
            elif response.status_code == 429:
                delay = 60
            if delay > 60 or attempt == 3:
                raise ValueError(
                    f"{url}: HTTP {response.status_code}, retry later (check quota)"
                )
        time.sleep(delay)


def read_cache(path):
    payload = path.read_bytes()
    meta = json.loads(path.with_suffix(".meta.json").read_text())
    if hashlib.sha256(payload).hexdigest() != meta["sha256"]:
        raise ValueError(f"Checksum mismatch for {path}, fetch with --refresh")
    return payload


def fetch(path, url, parse, refresh, request, *, coverage="date", **params):
    if path.exists() and not refresh:
        read_cache(path)
        print("Cached", path)
        return
    payload = request()
    values = parse(payload)[coverage]
    meta = {
        "source": url,
        "params": params,
        "retrieved": datetime.now(UTC).isoformat(),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "rows": len(values),
        **({"coverage": coverage} if coverage != "date" else {}),
        "start": str(values.min()),
        "end": str(values.max()),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2))
    print(path, meta["start"], meta["end"], len(values))
