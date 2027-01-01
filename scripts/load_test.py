"""Concurrent read load against a running instance, signed in as one synthetic user.

    uv run python scripts/load_test.py http://127.0.0.1:8000 user@example.com password --users 20 --seconds 30

Run it only against an instance you own.
"""

import argparse
import asyncio
import re
import statistics
import time

import httpx

PATHS = ["/", "/jobs/", "/candidates/", "/applications/", "/analytics/", "/resumes/", "/notifications/", "/health/"]


async def sign_in(client: httpx.AsyncClient, email: str, password: str) -> None:
    page = await client.get("/accounts/login/")
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.text)
    if not token:
        raise SystemExit("No sign-in form")
    data = {"csrfmiddlewaretoken": token[1], "email": email, "username": email, "password": password}
    response = await client.post("/accounts/login/", data=data, headers={"Referer": str(client.base_url)})
    if response.status_code != 302:
        raise SystemExit(f"Sign-in failed ({response.status_code})")


async def main(args) -> None:
    limits = httpx.Limits(max_connections=args.users)
    async with httpx.AsyncClient(base_url=args.url, limits=limits, timeout=30) as client:
        await sign_in(client, args.email, args.password)
        times: list[float] = []
        failures: dict[str, int] = {}
        stop = time.monotonic() + args.seconds

        async def user(offset: int) -> None:
            i = offset
            while time.monotonic() < stop:
                started = time.monotonic()
                try:
                    status = (await client.get(PATHS[i % len(PATHS)])).status_code
                except httpx.HTTPError as exc:
                    status = type(exc).__name__
                times.append(time.monotonic() - started)
                if status != 200:
                    failures[str(status)] = failures.get(str(status), 0) + 1
                i += 1

        await asyncio.gather(*(user(n) for n in range(args.users)))
    cuts = statistics.quantiles(times, n=100)
    print(f"users={args.users} seconds={args.seconds} requests={len(times)} per_second={len(times) / args.seconds:.1f}")
    print(f"median_ms={cuts[49] * 1000:.0f} p95_ms={cuts[94] * 1000:.0f} p99_ms={cuts[98] * 1000:.0f} failures={failures or 0}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("email")
    parser.add_argument("password")
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--seconds", type=int, default=30)
    asyncio.run(main(parser.parse_args()))
