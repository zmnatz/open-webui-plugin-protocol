# =============================================================== plugin runtime
# Appended to a plugin's function by the bundler (src/owpp/bundle.py) when the
# plugin also declares a tool, skills or artifacts (docs/runtime.md). The function is the
# parent: while it is enabled this installs (and keeps current) the plugin's tool, skills
# and artifacts, and when it is disabled or deleted it removes them again. Edit this
# file in src/owpp/runtime/, not in a deployed copy.
import asyncio as _asyncio
import hashlib as _hashlib
import json as _json
import sys as _sys
import time as _time
from typing import Optional as _Optional

from .lib.plugin_identity import PLUGIN_FUNCTION_ID, PLUGIN_TOOL_ID
from .lib.plugin_managed import managed_plan

# Monty, which runs a tool when Open-WebUI's tool sandbox is on, has neither of these. It runs the
# tool's module only to check it loads, never to start anything, so a tool without them is fine.
try:
    import logging as _logging
    import types as _types
except ImportError:
    _logging = None
    _types = None

_plog = _logging.getLogger(__name__ + ".plugin") if _logging else None
# {"tools": [{id, name, access, self, valves, content, stub?}], "skills": [{id, name, description, access, files: [{path, content, encoding?}]}],
#  "artifacts": [{id, title, access, files: [{path, content, encoding?}]}]}
__PLUGIN_DATA__ = '{"tools": [], "skills": [], "artifacts": []}'  # for imports; the bundler drops it
_PLUGIN = _json.loads(__PLUGIN_DATA__)
_PLUGIN_TAG = "plugin:"  # skills carry plugin:<function id> in their tags
_PLUGIN_EVENTS = {
    "function.enabled",
    "function.disabled",
    "function.updated",
    "function.valves_updated",  # INSTALL_TOOLS, INSTALL_SKILLS, INSTALL_ARTIFACTS, TOOL_VALVES
    "function.deleted",
}


def _plugin_state(function_id: str) -> "_types.ModuleType":
    """State that survives this module being loaded again (Open-WebUI reloads
    function modules), keyed by function id."""
    key = f"_plugin_runtime_{function_id}"
    module = _sys.modules.get(key)
    if module is None:
        module = _types.ModuleType(key)
        module.sink = None
        module.last = 0.0
        _sys.modules[key] = module
    return module


def _plugin_public_read() -> list:
    """Read for every signed-in user: Open-WebUI's `user:*` grant. (Not its `anyone:*` grant,
    which is a separate no-auth audience that its tool and skill access checks ignore.)"""
    return [{"principal_type": "user", "principal_id": "*", "permission": "read"}]


def _plugin_grant(grant) -> tuple:
    if isinstance(grant, dict):
        return (grant.get("principal_type"), grant.get("principal_id"), grant.get("permission"))
    return (
        getattr(grant, "principal_type", None),
        getattr(grant, "principal_id", None),
        getattr(grant, "permission", None),
    )


async def _plugin_repair_public(resource_type: str, item: dict, grants) -> None:
    """Runtimes before this one granted a public tool or skill to `anyone:*`, which
    Open-WebUI does not honour for them, so only admins could use it. Swap exactly that
    grant for `user:*` read, once, and leave any other grants as the admin set them."""
    if item["access"] != "public":
        return
    triples = [_plugin_grant(g) for g in grants or []]
    if ("anyone", "*", "read") not in triples or ("user", "*", "read") in triples:
        return
    from open_webui.models.access_grants import AccessGrants

    kept = [
        {"principal_type": a, "principal_id": b, "permission": c}
        for a, b, c in triples
        if (a, b, c) != ("anyone", "*", "read")
    ]
    await AccessGrants.set_access_grants(resource_type, item["id"], kept + _plugin_public_read())
    _plog.info("plugin: %s %r made readable by every user", resource_type, item["id"])


async def _plugin_valves(function_id: str) -> dict:
    """The function's stored valves that steer this runtime: INSTALL_TOOLS, INSTALL_SKILLS
    and INSTALL_ARTIFACTS (default on) and TOOL_VALVES, a JSON {tool id: {valve: value}}.
    Read from the database because a function's own valves are only applied to
    its instance when a chat runs it."""
    from open_webui.models.functions import Functions

    stored = await Functions.get_function_valves_by_id(function_id) or {}
    overrides = {}
    raw = stored.get("TOOL_VALVES")
    if raw:
        try:
            overrides = _json.loads(raw) if isinstance(raw, str) else dict(raw)
            if not isinstance(overrides, dict):
                raise ValueError("not an object")
        except ValueError:
            _plog.warning("plugin %s: TOOL_VALVES is not a JSON object; ignored", function_id)
            overrides = {}
    return {
        "groups": stored.get("ACCESS_GROUPS") or "",
        "admins": stored.get("SHARE_WITH_ADMINS") is True,
        "tools": stored.get("INSTALL_TOOLS", True) is not False,
        "skills": stored.get("INSTALL_SKILLS", True) is not False,
        "artifacts": stored.get("INSTALL_ARTIFACTS", True) is not False,
        "tool_valves": overrides,
    }


def _plugin_group_names(raw, item_id: str) -> list:
    """The group names for one item from the ACCESS_GROUPS valve: a comma-separated list
    for every item, or a JSON object {item id or "*": [names] or "a, b"}."""
    if isinstance(raw, str):
        raw = raw.strip()
        if raw.startswith("{"):
            try:
                raw = _json.loads(raw)
            except ValueError:
                _plog.warning("plugin: ACCESS_GROUPS is not valid JSON; ignored")
                return []
    if isinstance(raw, dict):
        raw = raw.get(item_id, raw.get("*", []))
    if isinstance(raw, str):
        raw = raw.split(",")
    return [str(n).strip() for n in raw or [] if str(n).strip()]


async def _plugin_share(function_id: str, valves: dict) -> None:
    """Add read grants beyond `access:`, each sync, and never remove one: a named group
    (`ACCESS_GROUPS`) for each item, and each admin user for an item that is not public, on every
    artifact and, with `SHARE_WITH_ADMINS`, on tools and skills. Never write: a sync replaces an edit.
    Open-WebUI has no admin group, so admins are listed one by one."""
    artifacts = _PLUGIN.get("artifacts", []) if valves["artifacts"] else []
    if not (valves["groups"] or valves["admins"] or artifacts):
        return
    from open_webui.models.access_grants import AccessGrants
    from open_webui.models.groups import Groups
    from open_webui.models.users import Users

    admin_ids = []
    if valves["admins"] or artifacts:
        result = await Users.get_users(filter={"roles": ["admin"]})
        admin_ids = [u.id for u in result.get("users", []) if u.role == "admin"]
    group_ids, missing = {}, set()

    async def group_id(name):
        if name not in group_ids:
            group = await Groups.get_group_by_name(name)
            group_ids[name] = group.id if group else None
            if group is None and name not in missing:
                missing.add(name)
                _plog.warning("plugin %s: ACCESS_GROUPS names no group %r; skipped", function_id, name)
        return group_ids[name]

    kinds = (
        ("tool", _PLUGIN["tools"], valves["tools"]),
        ("skill", _PLUGIN["skills"], valves["skills"]),
        ("artifact", artifacts, valves["artifacts"]),
    )
    for kind, items, installed in kinds:
        if not installed:
            continue
        for item in items:
            resource_id = plugin_artifact_id(item["id"], function_id) if kind == "artifact" else item["id"]
            if kind == "artifact":
                from open_webui.models.artifacts import Artifacts

                if await Artifacts.get_artifact_by_id(resource_id) is None:
                    continue
            principals = []
            for name in _plugin_group_names(valves["groups"], item["id"]):
                gid = await group_id(name)
                if gid:
                    principals.append(("group", gid))
            if item["access"] != "public" and (valves["admins"] or kind == "artifact"):
                principals += [("user", uid) for uid in admin_ids]
            for principal_type, principal_id in principals:
                await AccessGrants.grant_access(kind, resource_id, principal_type, principal_id, "read")


async def _plugin_sync(function_id: str) -> None:
    """Make Open-WebUI match the function's state. Never raises."""
    try:
        from open_webui.models.functions import Functions

        function = await Functions.get_function_by_id(function_id)
        if function is None or not function.is_active:
            await _plugin_remove(function_id)
            return
        valves = await _plugin_valves(function_id)
        if valves["tools"]:
            await _plugin_install_tools(function, valves["tool_valves"])
        else:
            await _plugin_remove(function_id, skills=False, artifacts=False)
        if valves["skills"]:
            await _plugin_install_skills(function)
        else:
            await _plugin_remove(function_id, tools=False, artifacts=False)
        if valves["artifacts"]:
            await _plugin_install_artifacts(function)
        else:
            await _plugin_remove(function_id, tools=False, skills=False)
        await _plugin_share(function_id, valves)
    except Exception:
        _plog.exception("plugin %s: could not sync its tool, skills and artifacts", function_id)


async def _plugin_apply_valves(item: dict, overrides: dict) -> None:
    """Set the valves plugin.yaml and TOOL_VALVES declare on the tool; other
    valves keep whatever the admin set."""
    wanted = {**(item.get("valves") or {}), **(overrides.get(item["id"]) or {})}
    if not wanted:
        return
    from open_webui.models.tools import Tools
    from open_webui.utils.plugin import load_tool_module_by_id

    current = await Tools.get_tool_valves_by_id(item["id"]) or {}
    merged = {**current, **wanted}
    if merged == current:
        return
    tool = await Tools.get_tool_by_id(item["id"])
    module, _, _ = await load_tool_module_by_id(item["id"], content=tool.content)
    if hasattr(module, "Valves"):
        try:
            module.Valves(**merged)  # refuse values the tool would reject
        except Exception as error:
            _plog.warning("plugin: valves for tool %r not applied: %s", item["id"], error)
            return
    await Tools.update_tool_valves_by_id(item["id"], merged)
    _plog.info("plugin: set valves %s on tool %r", sorted(wanted), item["id"])


async def _plugin_sandbox_on() -> bool:
    """Whether Open-WebUI runs workspace tools in its tool sandbox now."""
    try:
        from open_webui.utils.plugin import get_tool_sandbox_engine
    except ImportError:  # an Open-WebUI without the tool sandbox
        return False
    return await get_tool_sandbox_engine() is not None


# The SHA-256 of the code the runtime installed, in the tool's manifest: a tool whose code no
# longer has it was changed in Open-WebUI (by hand, or by the assistant's `manage_tool`).
_PLUGIN_DIGEST = "owpp_content_sha256"


def _plugin_digest(content: str) -> str:
    return _hashlib.sha256(content.encode()).hexdigest()


async def _plugin_install_tools(function, overrides: dict) -> None:
    if not _PLUGIN["tools"]:
        return
    # Imported lazily: these only exist inside Open-WebUI.
    from open_webui.models.tools import ToolForm, ToolMeta, Tools
    from open_webui.utils.plugin import load_tool_module_by_id
    from open_webui.utils.tools import get_tool_specs

    try:
        from open_webui.utils.plugin import replace_imports as rewrite
    except ImportError:  # newer Open-WebUI renamed it
        from open_webui.utils.plugin import upgrade_source as rewrite

    wanted = [item["id"] for item in _PLUGIN["tools"]]
    found = {}
    for tool_id in wanted:
        tool = await Tools.get_tool_by_id(tool_id)
        if tool is not None:
            found[tool_id] = tool
    owned = {
        tool_id
        for tool_id, tool in found.items()
        if (tool.meta.manifest or {}).get("parent_function_id") == function.id
    }
    # A tool it is about to install is its own too; one another owner has it does not claim.
    claimed = owned | (set(wanted) - (set(found) - owned))
    decision = managed_plan(list(found), wanted, claimed)

    # A tool with a stub (`sandbox: auto`) is the stub while Open-WebUI runs workspace tools in
    # its tool sandbox, and the real tool while it does not.
    stub_wanted = any(i.get("stub") for i in _PLUGIN["tools"]) and await _plugin_sandbox_on()
    for item in _PLUGIN["tools"]:
        tool = found.get(item["id"])
        if tool is not None and item["id"] not in owned:
            _plog.warning(
                "plugin %s: tool %r exists and is not this plugin's; left alone",
                function.id,
                item["id"],
            )
            continue
        if item["id"] not in decision.add and item["id"] not in decision.replace:
            continue
        source = function.content if item["self"] else item["content"]
        if item.get("stub") and stub_wanted:
            source = item["stub"]
        content = rewrite(source)
        recorded = None
        if tool is not None:
            await _plugin_repair_public("tool", item, getattr(tool, "access_grants", None))
            recorded = (tool.meta.manifest or {}).get(_PLUGIN_DIGEST)
            if tool.content == content and recorded:
                await _plugin_apply_valves(item, overrides)
                continue
            if tool.content != content and recorded and _plugin_digest(tool.content) != recorded:
                _plog.warning(
                    "plugin %s: tool %r was changed in Open-WebUI since the function installed "
                    "it; replaced with the plugin's code. The change is in the tool's history "
                    "(Workspace > Tools > %s > History)",
                    function.id,
                    item["id"],
                    item["id"],
                )
        module, frontmatter, _ = await load_tool_module_by_id(item["id"], content=content)
        meta = ToolMeta(
            description=(frontmatter or {}).get("description"),
            # The parent id lets the tool's own module notice, after a restart,
            # that the function was disabled while Open-WebUI was down.
            manifest={
                **(frontmatter or {}),
                "parent_function_id": function.id,
                _PLUGIN_DIGEST: _plugin_digest(content),
            },
            has_user_valves=hasattr(module, "UserValves"),
        )
        specs = get_tool_specs(module)
        if tool is None:
            form = ToolForm(
                id=item["id"],
                name=item["name"],
                content=content,
                meta=meta,
                access_grants=_plugin_public_read() if item["access"] == "public" else [],
            )
            await Tools.insert_new_tool(function.user_id, form, specs, module=module)
            _plog.info("plugin %s: installed tool %r", function.id, item["id"])
        else:
            # Access grants are left as the admin set them.
            await Tools.update_tool_by_id(
                item["id"],
                {
                    "content": content,
                    "meta": meta.model_dump(),
                    "specs": specs,
                    # Open-WebUI's tool history shows it beside the version.
                    "commit_message": f"owpp: installed by the function {function.id}",
                },
                user_id=function.user_id,
                module=module,
            )
            if tool.content == content:  # an older owpp installed it: only the hash is new
                _plog.info("plugin %s: recorded the hash of tool %r", function.id, item["id"])
            else:
                _plog.info("plugin %s: updated tool %r", function.id, item["id"])
        await _plugin_apply_valves(item, overrides)


async def _plugin_install_skills(function) -> None:
    if not _PLUGIN["skills"]:
        return
    from open_webui.models.skills import SkillForm, SkillMeta, Skills

    tag = _PLUGIN_TAG + function.id
    wanted = [item["id"] for item in _PLUGIN["skills"]]
    found = {}
    for skill_id in wanted:
        skill = await Skills.get_skill_by_id(skill_id)
        if skill is not None:
            found[skill_id] = skill
    owned = {skill_id for skill_id, skill in found.items() if tag in (skill.meta.tags or [])}
    # A skill it is about to install is its own too; one another owner has it does not claim.
    claimed = owned | (set(wanted) - (set(found) - owned))
    decision = managed_plan(list(found), wanted, claimed)

    for item in _PLUGIN["skills"]:
        skill = found.get(item["id"])
        if skill is not None and item["id"] not in owned:
            _plog.warning(
                "plugin %s: skill %r exists and is not this plugin's; left alone",
                function.id,
                item["id"],
            )
            continue
        if item["id"] not in decision.add and item["id"] not in decision.replace:
            continue
        meta = SkillMeta(tags=[tag])
        # The whole skill folder: SKILL.md plus any supporting files, sorted by path
        # the way Open-WebUI stores them.
        files = sorted(item["files"], key=lambda f: f["path"])
        if skill is None:
            await Skills.insert_new_skill(
                function.user_id,
                SkillForm(
                    id=item["id"],
                    name=item["name"],
                    description=item["description"],
                    files=files,
                    meta=meta,
                    is_active=True,
                    access_grants=_plugin_public_read() if item["access"] == "public" else [],
                ),
            )
            _plog.info(
                "plugin %s: installed skill %r (%d files)", function.id, item["id"], len(files)
            )
        else:
            await _plugin_repair_public("skill", item, getattr(skill, "access_grants", None))
        if skill is not None and (
            skill.name,
            skill.description,
            (skill.data or {}).get("files"),
        ) != (
            item["name"],
            item["description"],
            files,
        ):
            await Skills.update_skill_by_id(
                item["id"],
                {
                    "name": item["name"],
                    "description": item["description"],
                    "files": files,
                    "meta": meta.model_dump(),
                    # File updates must name the version they were based on.
                    "expected_version_id": skill.version_id,
                },
                user_id=function.user_id,
            )
            _plog.info(
                "plugin %s: updated skill %r (%d files)", function.id, item["id"], len(files)
            )


async def _plugin_remove(
    function_id: str, tools: bool = True, skills: bool = True, artifacts: bool = True
) -> None:
    """Remove what this plugin installed (its tools, skills or artifacts). Safe to
    call repeatedly; only things marked as this function's are touched."""
    from open_webui.models.skills import Skills
    from open_webui.models.tools import Tools

    found_tools = {}
    for item in _PLUGIN["tools"] if tools else []:
        tool = await Tools.get_tool_by_id(item["id"])
        if tool is not None:
            found_tools[item["id"]] = tool
    owned_tools = {
        tool_id
        for tool_id, tool in found_tools.items()
        if (tool.meta.manifest or {}).get("parent_function_id") == function_id
    }
    for tool_id in managed_plan(list(found_tools), [], owned_tools).remove:
        await Tools.delete_tool_by_id(tool_id)
        _plog.info("plugin %s: removed tool %r (function disabled or gone)", function_id, tool_id)

    found_skills = {}
    for item in _PLUGIN["skills"] if skills else []:
        skill = await Skills.get_skill_by_id(item["id"])
        if skill is not None:
            found_skills[item["id"]] = skill
    owned_skills = {
        skill_id
        for skill_id, skill in found_skills.items()
        if (_PLUGIN_TAG + function_id) in (skill.meta.tags or [])
    }
    for skill_id in managed_plan(list(found_skills), [], owned_skills).remove:
        await Skills.delete_skill_by_id(skill_id)
        _plog.info("plugin %s: removed skill %r (function disabled or gone)", function_id, skill_id)

    if artifacts:
        # Every artifact this function installed goes, including one its manifest no longer names.
        await _plugin_prune_artifacts(function_id, keep=set())


# ---- artifacts -------------------------------------------------------------------
#
# Open-WebUI's UI opens only an artifact whose id is a UUID. So the id is one made from the function
# id and the artifact's folder name, the same at every sync. The meta says which function's an
# artifact is, and keeps the SHA-256 of what the runtime installed, as a tool's manifest does.
_PLUGIN_ARTIFACT_META = "owpp"


def plugin_artifact_id(artifact: str, function_id: _Optional[str] = None) -> str:
    """The Open-WebUI id of the plugin's artifact `artifact` (its folder name in artifacts/).
    Its page is at /artifacts/<id>."""
    name = f"owpp:{function_id or PLUGIN_FUNCTION_ID}:{artifact}"
    # By hand: the tool sandbox has no uuid module, and the runtime is in a tool too.
    h = _hashlib.sha256(name.encode()).hexdigest()
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _plugin_artifact_digest(title: str, files) -> str:
    """The SHA-256 of an artifact's title and its files' (path, SHA-256)."""
    return _hashlib.sha256(_json.dumps([title, sorted(files)]).encode()).hexdigest()


def _plugin_file_bytes(file: dict) -> bytes:
    if file.get("encoding") == "base64":
        import base64

        return base64.b64decode(file["content"])
    return file["content"].encode()


def _plugin_item_digest(item: dict) -> str:
    files = [(f["path"], _hashlib.sha256(_plugin_file_bytes(f)).hexdigest()) for f in item["files"]]
    return _plugin_artifact_digest(item["title"], files)


def _plugin_installed_digest(artifact) -> str:
    files = [(f["path"], f["hash"]) for f in (artifact.data or {}).get("files", [])]
    return _plugin_artifact_digest(artifact.title, files)


async def _plugin_db(work):
    """Run `work(db)` in a database session. (The tool sandbox cannot parse `async with`, and
    the runtime is in a tool too.)"""
    from open_webui.internal.db import get_async_db_context

    context = get_async_db_context()
    db = await context.__aenter__()
    try:
        result = await work(db)
    except BaseException as error:
        await context.__aexit__(type(error), error, error.__traceback__)
        raise
    await context.__aexit__(None, None, None)
    return result


async def _plugin_mark_artifact(artifact_id: str, function_id: str, digest: str) -> None:
    from open_webui.models.artifacts import Artifact

    async def mark(db):
        row = await db.get(Artifact, artifact_id)
        if row is not None:
            owned = {"parent_function_id": function_id, _PLUGIN_DIGEST: digest}
            row.meta = {**(row.meta or {}), _PLUGIN_ARTIFACT_META: owned}
            await db.commit()

    await _plugin_db(mark)


async def _plugin_install_artifacts(function) -> None:
    artifacts = _PLUGIN.get("artifacts") or []
    if not artifacts:
        return
    try:
        import open_webui.models.artifacts  # noqa: F401
    except ImportError:
        _plog.warning(
            "plugin %s: this Open-WebUI has no artifacts (they came in v0.14.1); not installed",
            function.id,
        )
        return
    # One the plugin no longer has goes.
    await _plugin_prune_artifacts(
        function.id, keep={plugin_artifact_id(item["id"], function.id) for item in artifacts}
    )
    from open_webui.models.artifacts import Artifacts
    from open_webui.utils.artifacts import apply_operations, delete_contents, update_artifact

    # Open-WebUI's artifact code reads only the id of the user who makes a change.
    owner = _types.SimpleNamespace(id=function.user_id)
    message = f"owpp: installed by the function {function.id}"
    for item in artifacts:
        artifact_id = plugin_artifact_id(item["id"], function.id)
        wanted = _plugin_item_digest(item)
        puts = [
            {
                "op": "put",
                "path": f["path"],
                "content": f["content"],
                **({"encoding": "base64"} if f.get("encoding") == "base64" else {}),
            }
            for f in item["files"]
        ]
        artifact = await Artifacts.get_artifact_by_id(artifact_id)
        if artifact is None:
            files, stored = await apply_operations(artifact_id, [], puts, None, owner, {})
            try:
                await Artifacts.insert_new_artifact(
                    artifact_id,
                    function.user_id,
                    item["title"],
                    {"files": files, "tools": []},
                    access_grants=_plugin_public_read() if item["access"] == "public" else [],
                    commit_message=message,
                )
            except BaseException:
                await delete_contents(stored)
                raise
            await _plugin_mark_artifact(artifact_id, function.id, wanted)
            _plog.info("plugin %s: installed artifact %r", function.id, item["id"])
            continue
        recorded = ((artifact.meta or {}).get(_PLUGIN_ARTIFACT_META) or {}).get(_PLUGIN_DIGEST)
        current = _plugin_installed_digest(artifact)
        if current == wanted:
            if recorded != wanted:
                await _plugin_mark_artifact(artifact_id, function.id, wanted)
            continue
        if recorded and current != recorded:
            _plog.warning(
                "plugin %s: artifact %r was changed in Open-WebUI since the function installed "
                "it; replaced with the plugin's files. The change is in the artifact's history",
                function.id,
                item["id"],
            )
        paths = {f["path"] for f in item["files"]}
        # Files the plugin no longer has go first, so a file can become a folder.
        deletes = [
            {"op": "delete", "path": f["path"]}
            for f in (artifact.data or {}).get("files", [])
            if f["path"] not in paths
        ]
        # Access grants and what the page saved stay as they are.
        await update_artifact(
            None,
            owner,
            artifact,
            title=item["title"],
            operations=deletes + puts,
            commit_message=message,
        )
        await _plugin_mark_artifact(artifact_id, function.id, wanted)
        _plog.info("plugin %s: updated artifact %r", function.id, item["id"])


async def _plugin_prune_artifacts(function_id: str, keep) -> None:
    """Delete this function's artifacts whose ids are not in `keep`."""
    try:
        from open_webui.models.artifacts import Artifact, Artifacts
        from open_webui.utils.artifacts import delete_artifact
    except ImportError:  # an Open-WebUI before artifacts (v0.14.1)
        return
    from sqlalchemy import select

    async def rows(db):
        query = select(Artifact.id, Artifact.meta)
        return [(row[0], row[1]) for row in (await db.execute(query)).all()]

    # owpp 0.12.4 and before used the id owpp-<function id>-<artifact id>.
    old = f"owpp-{function_id}-"
    for artifact_id, meta in await _plugin_db(rows):
        owner = ((meta or {}).get(_PLUGIN_ARTIFACT_META) or {}).get("parent_function_id")
        if artifact_id in keep or not (owner == function_id or artifact_id.startswith(old)):
            continue
        artifact = await Artifacts.get_artifact_by_id(artifact_id)
        if artifact is not None:
            await delete_artifact(artifact)
            _plog.info("plugin %s: removed artifact %r", function_id, artifact.title)


async def plugin_artifact_state(artifact: str, changes: dict) -> _Optional[dict]:
    """Save `changes` in the state of the plugin's artifact `artifact` (its folder name in
    artifacts/), and send them to each page that has it open. Its page reads them with
    `openwebui.get(key)` or `openwebui.watch(key, callback)`. A value of None removes a key.
    Returns the whole state, or None when the artifact is not installed."""
    from fastapi import HTTPException
    from open_webui.utils.artifacts import set_artifact_state

    function_id = PLUGIN_FUNCTION_ID
    if not function_id:
        return None
    artifact_id = plugin_artifact_id(artifact, function_id)
    for attempt in range(2):
        try:
            return await set_artifact_state(artifact_id, changes)
        except HTTPException as error:
            if error.status_code != 404 or attempt:
                break
            # The function may run before the runtime's first sync, at startup.
            await _plugin_sync(function_id)
    _plog.warning("plugin %s: no artifact %r to save to", function_id, artifact)
    return None


async def plugin_ensure() -> None:
    """Sync now unless a sync ran in the last few seconds. Cheap enough to call
    from a Filter's inlet, which retries a sync that failed at startup."""
    function_id = PLUGIN_FUNCTION_ID
    if not function_id:
        return
    state = _plugin_state(function_id)
    if _time.monotonic() - state.last < 10:
        return
    state.last = _time.monotonic()
    await _plugin_sync(function_id)


class _PluginSink:
    """Open-WebUI stops loading a function once it is disabled, so the function's
    own code never sees that. An event sink is the hook that still runs; it
    resyncs when this function is enabled, disabled, updated or deleted, or when an
    admin saves its valves (a user saving their own UserValves is not a reason)."""

    function_id: _Optional[str] = None

    # Open-WebUI 0.10.0 calls handle_event(app, event, request=...); newer
    # versions call handle_event(request, event). Accept either.
    async def handle_event(self, first, event, **kwargs) -> None:
        if not self.function_id:
            return
        get = event.get if isinstance(event, dict) else lambda key: getattr(event, key, None)
        if (get("subject") or {}).get("id") != self.function_id:
            return
        if get("event") not in _PLUGIN_EVENTS:
            return
        if (get("data") or {}).get("scope") == "user":
            return
        await _plugin_sync(self.function_id)


async def _plugin_check_parent() -> None:
    """Run when the tool's module loads: remove the plugin if its function was
    disabled while Open-WebUI was down (the function never loaded to notice)."""
    tool_id = PLUGIN_TOOL_ID
    if not tool_id:
        return
    try:
        from open_webui.models.functions import Functions
        from open_webui.models.tools import Tools

        tool = await Tools.get_tool_by_id(tool_id)
        parent = ((tool.meta.manifest or {}) if tool else {}).get("parent_function_id")
        if not parent:
            return
        function = await Functions.get_function_by_id(parent)
        if function is None or not function.is_active:
            await _plugin_remove(parent)
    except Exception:
        _plog.exception("plugin: could not check the tool's parent function")


def _plugin_start() -> None:
    try:
        loop = _asyncio.get_running_loop()
    except RuntimeError:
        return
    function_id = PLUGIN_FUNCTION_ID
    if function_id:
        try:
            from open_webui.events import EVENT_SINKS
        except Exception:
            EVENT_SINKS = None
        state = _plugin_state(function_id)
        if EVENT_SINKS is not None and not isinstance(state.sink, _PluginSink):
            if state.sink is not None:
                try:
                    EVENT_SINKS.remove(state.sink)
                except ValueError:
                    pass
            state.sink = _PluginSink()
            EVENT_SINKS.append(state.sink)
        if state.sink is not None:
            state.sink.function_id = function_id
        loop.create_task(plugin_ensure())
    elif PLUGIN_TOOL_ID:
        loop.create_task(_plugin_check_parent())


if _logging is not None:  # not in the tool sandbox
    _plugin_start()
