"""Fetching a document from a URL without letting it reach the server's own network.

A URL given by a caller must not be usable to read services on the host or the internal network (server-side
request forgery). Every address a host resolves to has to be public, also after each redirect, and the request goes
to the address that was checked, so a second name lookup cannot point it elsewhere.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import socket

import httpx

ALLOWED_PRIVATE_HOSTS_ENV = "INGEST_URL_ALLOWED_PRIVATE_HOSTS"
MAX_REDIRECTS = 5
_REDIRECTS = {301, 302, 303, 307, 308}


class BlockedUrlError(ValueError):
    """The URL may not be fetched; the message is safe to show to the caller."""


def resolve_host(host: str) -> list[str]:
    """Addresses of a host name or literal address, IPv4 first."""
    found = {str(info[4][0]) for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    return sorted(found, key=lambda address: (":" in address, address))


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


def checked_addresses(url: httpx.URL) -> list[str]:
    """Addresses the URL may be fetched from.

    Raises:
        BlockedUrlError: The scheme is not http(s), or the host is not public and not listed in
            ``INGEST_URL_ALLOWED_PRIVATE_HOSTS`` (comma separated host names or addresses).
        httpx.ConnectError: The host name does not resolve.
    """
    if url.scheme not in ("http", "https"):
        raise BlockedUrlError(f"URL scheme must be http or https, got: {url.scheme}")
    try:
        addresses = resolve_host(url.host)
    except OSError as e:
        raise httpx.ConnectError(f"Host name does not resolve: {url.host}") from e
    allowed = {h.strip().lower() for h in os.getenv(ALLOWED_PRIVATE_HOSTS_ENV, "").split(",") if h.strip()}
    if url.host.lower() not in allowed and not all(_is_public(a) for a in addresses):
        raise BlockedUrlError(f"URL points to a non-public address. To allow it, add the host to {ALLOWED_PRIVATE_HOSTS_ENV}.")
    return addresses


async def get_public_url(client: httpx.AsyncClient, url: str) -> httpx.Response:
    """GET a URL, following redirects, checking each target. ``client`` must not follow redirects itself."""
    target = httpx.URL(url)
    for _ in range(MAX_REDIRECTS + 1):
        addresses = await asyncio.to_thread(checked_addresses, target)
        for position, address in enumerate(addresses, 1):
            try:
                response = await client.get(
                    target.copy_with(host=address),
                    headers={"Host": target.netloc.decode("ascii")},
                    extensions={"sni_hostname": target.host},
                )
                break
            except httpx.ConnectError:
                if position == len(addresses):
                    raise
        if response.status_code not in _REDIRECTS:
            return response
        target = target.join(response.headers["location"])
    raise BlockedUrlError(f"URL redirects more than {MAX_REDIRECTS} times")
