import asyncio
import json
from dataclasses import asdict

from backend.app.crawler.service import run_crawl


def main() -> None:
    summary = asyncio.run(run_crawl())
    print(json.dumps(asdict(summary), indent=2, default=str))


if __name__ == "__main__":
    main()
