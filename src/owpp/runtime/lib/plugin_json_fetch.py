# Plugin JSON fetch library (docs/libraries.md), inserted by `include: [json_fetch]`.
# Read a JSON document over HTTP, with an optional bearer key and a timeout.

import logging as _logging

import aiohttp as _aiohttp

_fetch_log = _logging.getLogger(__name__ + ".fetch")


async def plugin_fetch_json(url, key=None, timeout=15, trust_env=True):
    """`url`'s JSON, with `Authorization: Bearer <key>` only when `key` is set, and a
    session timeout of `timeout` seconds. A non-ok answer is logged with its status and
    raises RuntimeError, so the caller can stop before it writes anything."""
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    client_timeout = _aiohttp.ClientTimeout(total=timeout)
    async with _aiohttp.ClientSession(timeout=client_timeout, trust_env=trust_env) as session:
        async with session.get(url, headers=headers) as response:
            if not 200 <= response.status < 300:
                body = await response.text()
                _fetch_log.error("GET %s: HTTP %s: %s", url, response.status, body[:300])
                raise RuntimeError(f"HTTP {response.status}: {body[:300]}")
            return await response.json()


# end plugin json fetch library
