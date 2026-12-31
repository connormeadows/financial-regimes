import argparse
import ssl
from zipfile import BadZipFile

import httpx
from dotenv import load_dotenv

from .sources import french


def main():
    parser = argparse.ArgumentParser(prog="120th-congress")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("fetch")
    fetch.add_argument("source", choices=["french", "tiingo", "voteview"])
    fetch.add_argument("--refresh", action="store_true")
    commands.add_parser("build")
    commands.add_parser("report").add_argument(
        "name", choices=["historical", "proxies", "delegations"]
    )
    args = parser.parse_args()
    try:
        if args.command == "fetch":
            from .sources import tiingo, voteview

            if args.source == "tiingo":
                load_dotenv(".env")
            provider = {"french": french, "tiingo": tiingo, "voteview": voteview}[
                args.source
            ]
            with httpx.Client(
                timeout=60, verify=ssl.create_default_context(), follow_redirects=True
            ) as client:
                provider.fetch_all(client, args.refresh)
        else:
            from .analysis import historical

            if args.command == "build":
                historical.build()
                from .analysis import delegations

                delegations.build_if_cached()
            elif args.name == "delegations":
                from .analysis import delegations

                delegations.report()
            elif args.name == "proxies":
                from .analysis import proxies

                proxies.report()
            else:
                historical.report()
    except (OSError, ValueError, httpx.HTTPError, BadZipFile) as exc:
        parser.error(str(exc))
