import asyncio
import csv
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.companies import BOARD_URLS, find_by_name
from app.config import DATA
from app.sources import ATS, client


async def main():
    names = [line.strip() for line in (DATA / "candidates.txt").read_text(encoding="utf-8").splitlines() if line.strip()]
    limit = asyncio.Semaphore(12)
    async with client() as http:

        async def check(entry):
            name, *board = entry.split("|")
            async with limit:
                try:
                    if board:
                        ats, slug = board
                        return name, (ats, slug, name, await ATS[ats](http, slug, name))
                    return name, await find_by_name(http, name)
                except Exception as error:
                    return name, error

        results = await asyncio.gather(*(check(name) for name in dict.fromkeys(names)))

    found, missing, failed = {}, [], []
    for name, match in results:
        if not isinstance(match, tuple):
            (failed if match else missing).append(name)
            continue
        ats, slug, _, posts = match
        found[(ats, slug)] = [name, ats, slug, BOARD_URLS[ats].format(slug), len(posts), date.today().isoformat()]
    with open(DATA / "companies.csv", "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["name", "ats", "slug", "careers_url", "open_jobs", "verified_on"])
        writer.writerows(sorted(found.values(), key=lambda company: company[0].lower()))
    print(f"{len(found)} companies verified, {len(missing)} without a public board")
    print("Not found:", ", ".join(missing))
    print("Could not check, run again:", ", ".join(failed) or "none")


asyncio.run(main())
