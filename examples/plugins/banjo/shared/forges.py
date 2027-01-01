# Which site a repository is on, and the repositories that the owner has on each. The documents of a
# repository can say it, and the agent reads those. What is here looks at the checkout's origin, and then at
# the command-line tools that are signed in on the machine.

from __future__ import annotations

import asyncio
import re
import shlex
from urllib.parse import urlsplit

from shared.boards import Board, BoardError, load_boards
from shared.forge import Forge, NotInstalled
from shared.forgejo import Forgejo
from shared.github import GitHub
from shared.gitlab import GitLab
from shared.machine import Shell

KINDS: dict[str, type[Forge]] = {"github": GitHub, "gitlab": GitLab, "forgejo": Forgejo}
# The sites that everybody knows, and then what the name of an own server often says.
SITES = {"github.com": "github", "gitlab.com": "gitlab", "codeberg.org": "forgejo"}
HINTS = {"github": "github", "gitlab": "gitlab", "forgejo": "forgejo", "gitea": "forgejo"}


def forge_of(user, board: Board) -> Forge:
    return KINDS[board.forge](user, board.machine_id, board.repo, board.host)


def server_name(host: str) -> str:
    """A server's name, without the scheme and the port."""
    return urlsplit(host if "://" in host else f"//{host}").hostname or ""


def host_in(url: str) -> str:
    """The server that a remote's address names, as Board.host has it, or "" for a path."""
    parts = urlsplit(url) if "://" in url else None
    if parts and parts.scheme in ("http", "https"):
        host = parts.netloc.rpartition("@")[2]
        return f"http://{host}" if parts.scheme == "http" else host
    if parts:  # the port is the one of ssh
        return (parts.hostname or "") if parts.scheme != "file" else ""
    found = re.match(r"(?:[^@/]+@)?([^:/]+):(?!/)", url)  # git@host:owner/name
    return found[1] if found else ""


def site_of(host: str) -> str:
    """Which of the sites that everybody knows this is, or "". They have ssh.github.com, too."""
    return next((site for site in SITES if f".{server_name(host)}".endswith(f".{site}")), "")


async def origin_host(shell: Shell, directory: str) -> str:
    """The server of the checkout's origin. ssh can have a short name for it."""
    url = await shell.run(f"git -C {shlex.quote(directory)} remote get-url origin", "git remote")
    host = host_in(url.splitlines()[-1].strip() if url else "")
    if host and "." not in server_name(host) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", host):
        said = await shell.run(f"ssh -G {host} 2>/dev/null || true", "ssh")
        found = re.search(r"^hostname (\S+)", said, re.M)
        host = found[1] if found else host
    return host


async def signed_in(
    user, machine_id: str, forge: str = ""
) -> tuple[list[tuple[str, str]], dict[str, BoardError]]:
    """The servers that the command-line tools are signed in to, each with its forge, and why other
    tools cannot be used."""
    kinds = [key for key in KINDS if forge in ("", key)]
    answers = await asyncio.gather(
        *(KINDS[key](user, machine_id).hosts() for key in kinds), return_exceptions=True
    )
    places, problems = [], {}
    for key, answer in zip(kinds, answers, strict=True):
        if isinstance(answer, BoardError):
            problems[key] = answer
        elif isinstance(answer, BaseException):
            raise answer
        else:
            places += [(key, host) for host in answer]
    return places, problems


def usable(problems: dict[str, BoardError]) -> list[str]:
    """What is wrong with the tools. One that is not there matters only when no other one is."""
    there = [str(why) for why in problems.values() if not isinstance(why, NotInstalled)]
    return there or [str(why) for why in problems.values()]


async def place_of(
    user, machine_id: str, directory: str, forge: str = "", host: str = ""
) -> tuple[str, str]:
    """The forge and the server of a checkout's repository. What the caller knows already stays."""
    if forge and (host or forge == "github"):
        return forge, host
    if not directory.startswith("/"):
        raise BoardError("Use the absolute path of the checkout.")
    there = host or await origin_host(Shell(user, machine_id), directory)
    if site := site_of(there):
        if forge not in ("", SITES[site]):
            raise BoardError(f"The checkout's origin is on {site}, and that is not {forge}.")
        return SITES[site], site
    places, problems = await signed_in(user, machine_id, forge)
    if there:
        places = [place for place in places if server_name(place[1]) == server_name(there)]
    if len(places) == 1:
        return places[0]
    hint = forge or next((key for word, key in HINTS.items() if word in server_name(there)), "")
    if not hint:  # the only tool that is there and works with a server of its own
        absent = [key for key, why in problems.items() if isinstance(why, NotInstalled)]
        kinds = [key for key in KINDS if key != "github" and key not in absent]
        hint = kinds[0] if len(kinds) == 1 else ""
    if there and hint:
        return hint, there
    if not (there or places) and (unused := usable(problems)):
        raise BoardError(" ".join(unused))
    where = f"on {server_name(there)}" if there else "on a server that its origin does not name"
    raise BoardError(
        f"Nothing says which kind of site this repository is on: it is {where}. Ask the user whether "
        "that is github, gitlab or forgejo, and give forge. Give host too, if it is a server of its "
        "own."
    )


async def search_repos(
    user, machine_id: str, query: str, everywhere: bool, forge: str = "", host: str = ""
) -> list[dict]:
    """Repositories that match, on each site that a command-line tool is signed in to."""
    if forge and host:
        places, problems = [(forge, host)], {}
    else:
        places, problems = await signed_in(user, machine_id, forge)
        places = [
            place for place in places if not host or server_name(place[1]) == server_name(host)
        ]
    answers = await asyncio.gather(
        *(
            KINDS[key](user, machine_id, host=there).search(query, everywhere)
            for key, there in places
        ),
        return_exceptions=True,
    )
    boards = {
        (board.forge, server_name(board.server), board.repo.lower())
        for board in await load_boards(user.id)
    }
    found, failed = [], []
    for (key, there), answer in zip(places, answers, strict=True):
        if isinstance(answer, BoardError):
            failed.append(f"{server_name(there)}: {answer}")
            continue
        if isinstance(answer, BaseException):
            raise answer
        found += [
            {
                **repo,
                "forge": key,
                "host": there,
                "has_board": (key, server_name(there), repo["repo"].lower()) in boards,
            }
            for repo in answer
        ]
    if len(failed) == len(places):
        raise BoardError(" ".join(failed or usable(problems)) or f"No tool is signed in to {host}.")
    return found + [{"error": why} for why in failed]
