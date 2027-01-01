# =============================================================== plugin runtime
# Appended to a plugin's function by the bundler (src/owpp/bundle.py) when the
# plugin also declares a tool, skills, artifacts, prompts or models (docs/runtime.md). The
# function is the parent: while it is enabled this installs (and keeps current) what the plugin
# declares, and when it is disabled or deleted it removes it again. Edit this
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
#  "artifacts": [{id, title, access, tools?, files: [{path, content, encoding?}]}],
#  "prompts": [{id, name, tags, access, content}],
#  "models": [{id, name, access, params, meta, capabilities, tags, base: {prefer, needs, required},
#              uses: [{plugin, required, tools?, skills?, function?}], knowledge: [id or name | {env, default}]}]}
__PLUGIN_DATA__ = '{"tools": [], "skills": [], "artifacts": []}'  # for imports; the bundler drops it
_PLUGIN = _json.loads(__PLUGIN_DATA__)
_PLUGIN_KINDS = ("tools", "skills", "artifacts", "prompts", "models")  # in the order they install
_PLUGIN_TAG = "plugin:"  # skills carry plugin:<function id> in their tags
_PLUGIN_EVENTS = {
    "function.enabled",
    "function.disabled",
    "function.updated",
    "function.valves_updated",  # INSTALL_..., TOOL_VALVES, MODEL_...
    "function.deleted",
}
# What else can change what a model of this plugin refers to, or is based on.
_PLUGIN_MODEL_EVENTS = {
    "knowledge.created",
    "knowledge.updated",  # its name
    "knowledge.access_updated",  # which of two with one name is public
    "knowledge.deleted",
    "model.available",
    "model.unavailable",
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
    """The function's stored valves that steer this runtime: INSTALL_TOOLS and the like, one
    for each kind (default on), TOOL_VALVES, a JSON {tool id: {valve: value}}, and each model's
    MODEL_BASE_... and MODEL_KNOWLEDGE_....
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
    models = [item["id"] for item in _PLUGIN.get("models") or []]
    return {
        "groups": stored.get("ACCESS_GROUPS") or "",
        "admins": stored.get("SHARE_WITH_ADMINS") is True,
        **{k: stored.get(f"INSTALL_{k.upper()}", True) is not False for k in _PLUGIN_KINDS},
        "tool_valves": overrides,
        "bases": {m: stored.get(_plugin_base_valve(m)) for m in models},
        "knowledge": {m: stored.get(_plugin_knowledge_valve(m)) for m in models},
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
    artifact and, with `SHARE_WITH_ADMINS`, on the rest. Never write: a sync replaces an edit.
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
        ("prompt", _PLUGIN.get("prompts") or [], valves["prompts"]),
        ("model", _PLUGIN.get("models") or [], valves["models"]),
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
            elif kind in ("prompt", "model"):
                resource_id = await _plugin_own_id(kind, item["id"], function_id)
                if resource_id is None:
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


async def _plugin_own_id(kind: str, item_id: str, function_id: str) -> _Optional[str]:
    """The Open-WebUI id of the plugin's prompt or model, or None when it is not installed (or a
    person has one of that name)."""
    if kind == "prompt":
        from open_webui.models.prompts import Prompts

        row = await Prompts.get_prompt_by_command(item_id)
        meta = (row.meta or {}) if row else {}
    else:
        from open_webui.models.models import Models

        row = await Models.get_model_by_id(item_id)
        meta = row.meta.model_dump() if row else {}
    own = meta.get(_PLUGIN_ARTIFACT_META) or {}
    return row.id if own.get("parent_function_id") == function_id else None


async def _plugin_sync(function_id: str) -> None:
    """Make Open-WebUI match the function's state, then tell the other plugins. Never raises."""

    async def work():
        await _plugin_sync_now(function_id)

    await _plugin_locked(function_id, work)
    _plugin_announce(function_id)


async def _plugin_sync_now(function_id: str) -> None:
    try:
        from open_webui.models.functions import Functions

        function = await Functions.get_function_by_id(function_id)
        if function is None or not function.is_active:
            await _plugin_remove(function_id)
            return
        valves = await _plugin_valves(function_id)
        await _plugin_remove(function_id, [k for k in _PLUGIN_KINDS if not valves[k]])
        if valves["tools"]:
            await _plugin_install_tools(function, valves["tool_valves"])
        if valves["skills"]:
            await _plugin_install_skills(function)
        if valves["artifacts"]:
            await _plugin_install_artifacts(function)
        if valves["prompts"]:
            await _plugin_install_prompts(function)
        if valves["models"]:  # last: a model refers to the rest
            await _plugin_install_models(function, valves)
        await _plugin_share(function_id, valves)
    except Exception:
        _plog.exception("plugin %s: could not sync what it installs", function_id)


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


async def _plugin_remove(function_id: str, kinds=_PLUGIN_KINDS) -> None:
    """Remove what this plugin installed, of these kinds. Safe to call repeatedly; only
    things marked as this function's are touched."""
    if "models" in kinds:
        await _plugin_prune_models(function_id, keep=set())
    if "prompts" in kinds:
        await _plugin_prune_prompts(function_id, keep=set())
    from open_webui.models.skills import Skills
    from open_webui.models.tools import Tools

    found_tools = {}
    for item in _PLUGIN["tools"] if "tools" in kinds else []:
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
    for item in _PLUGIN["skills"] if "skills" in kinds else []:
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

    if "artifacts" in kinds:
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


def _plugin_artifact_digest(title: str, files, tools) -> str:
    """The SHA-256 of an artifact's title, its files' (path, SHA-256) and its tools. Without tools
    it is the one that an owpp before them recorded."""
    parts = [title, sorted(files), *([sorted(tools)] if tools else [])]
    return _hashlib.sha256(_json.dumps(parts).encode()).hexdigest()


def _plugin_artifact_tools(item: dict) -> list:
    """The tools that the page may call, as Open-WebUI saves them. Each is a built-in one. Open-WebUI
    itself knows which of these only read."""
    names = [tool.removeprefix("builtin.") for tool in dict.fromkeys(item.get("tools") or [])]
    return [
        {
            "namespace": "builtin",
            "name": name,
            "source": {"type": "builtin", "name": name},
            "read_only": False,
        }
        for name in names
    ]


def _plugin_tool_names(tools) -> list:
    return [f"{tool['namespace']}.{tool['name']}" for tool in tools]


def _plugin_file_bytes(file: dict) -> bytes:
    if file.get("encoding") == "base64":
        import base64

        return base64.b64decode(file["content"])
    return file["content"].encode()


def _plugin_item_digest(item: dict) -> str:
    files = [(f["path"], _hashlib.sha256(_plugin_file_bytes(f)).hexdigest()) for f in item["files"]]
    return _plugin_artifact_digest(
        item["title"], files, _plugin_tool_names(_plugin_artifact_tools(item))
    )


def _plugin_installed_digest(artifact) -> str:
    data = artifact.data or {}
    files = [(f["path"], f["hash"]) for f in data.get("files", [])]
    return _plugin_artifact_digest(
        artifact.title, files, _plugin_tool_names(data.get("tools") or [])
    )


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
                    {"files": files, "tools": _plugin_artifact_tools(item)},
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
                "it; replaced with the plugin's version. The change is in the artifact's history",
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
        # Access grants and what the page saved stay as they are. The tools go in with the artifact:
        # as names, Open-WebUI would look them up for a signed-in user, and a sync has none.
        data = {**(artifact.data or {}), "tools": _plugin_artifact_tools(item)}
        await update_artifact(
            None,
            owner,
            artifact.model_copy(update={"data": data}),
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


# ---- prompts and models -----------------------------------------------------------
#
# A prompt and a model say whose they are in their meta, as an artifact does. The plugin owns a
# prompt whole. It owns a model's name, instructions, parameters and what it refers to; the admin
# owns its base model, its access and its on/off switch, and anything they add to it.


def _plugin_hash(value) -> str:
    return _plugin_digest(_json.dumps(value, sort_keys=True))


async def _plugin_owned_rows(function_id: str, table) -> dict:
    """{id: this runtime's meta} of the rows of `table` that this function installed."""
    from sqlalchemy import select

    async def rows(db):
        return [(row[0], row[1]) for row in (await db.execute(select(table.id, table.meta))).all()]

    found = {}
    for row_id, meta in await _plugin_db(rows):
        own = (meta or {}).get(_PLUGIN_ARTIFACT_META)
        if isinstance(own, dict) and own.get("parent_function_id") == function_id:
            found[row_id] = own
    return found


async def _plugin_prune_prompts(function_id: str, keep) -> None:
    """Delete this function's prompts whose commands are not in `keep`."""
    try:
        from open_webui.models.prompts import Prompt, Prompts
    except ImportError:
        return
    for prompt_id in await _plugin_owned_rows(function_id, Prompt):
        prompt = await Prompts.get_prompt_by_id(prompt_id)
        if prompt is not None and prompt.command not in keep:
            await Prompts.delete_prompt_by_id(prompt_id)
            _plog.info("plugin %s: removed prompt /%s", function_id, prompt.command)


async def _plugin_install_prompts(function) -> None:
    prompts = _PLUGIN.get("prompts") or []
    await _plugin_prune_prompts(function.id, keep={item["id"] for item in prompts})
    if not prompts:
        return
    from open_webui.models.prompts import PromptForm, Prompts

    for item in prompts:
        prompt = await Prompts.get_prompt_by_command(item["id"])
        own = ((prompt.meta or {}).get(_PLUGIN_ARTIFACT_META) or {}) if prompt else {}
        if prompt is not None and own.get("parent_function_id") != function.id:
            _plog.warning(
                "plugin %s: prompt /%s exists and is not this plugin's; left alone",
                function.id,
                item["id"],
            )
            continue
        wanted = _plugin_hash([item["name"], item["content"], item["tags"]])
        if prompt is not None:
            current = _plugin_hash([prompt.name, prompt.content, prompt.tags or []])
            if current == wanted:
                continue
            if current != own.get(_PLUGIN_DIGEST):
                _plog.warning(
                    "plugin %s: prompt /%s was changed in Open-WebUI since the function installed "
                    "it; replaced with the plugin's text. The change is in the prompt's history",
                    function.id,
                    item["id"],
                )
        mark = {"parent_function_id": function.id, _PLUGIN_DIGEST: wanted}
        form = PromptForm(
            command=item["id"],
            name=item["name"],
            content=item["content"],
            tags=item["tags"],
            meta={**((prompt.meta or {}) if prompt else {}), _PLUGIN_ARTIFACT_META: mark},
            access_grants=_plugin_public_read() if item["access"] == "public" else [],
            commit_message=f"owpp: installed by the function {function.id}",
        )
        if prompt is None:
            done = await Prompts.insert_new_prompt(function.user_id, form)
        else:  # an update leaves the access grants as they are
            done = await Prompts.update_prompt_by_id(prompt.id, form, function.user_id)
        if done is None:
            _plog.warning("plugin %s: could not write prompt /%s", function.id, item["id"])
        else:
            _plog.info("plugin %s: wrote prompt /%s", function.id, item["id"])


def _plugin_app_state():
    """The state of Open-WebUI's app, or None before it has started."""
    return getattr(getattr(_sys.modules.get("open_webui.main"), "app", None), "state", None)


def _plugin_known_bases() -> dict:
    """{id: model} of the models Open-WebUI last listed that a model can be based on: not
    another workspace model, nor a router model."""
    known = getattr(_plugin_app_state(), "MODELS", None) or {}
    return {
        m["id"]: m for m in list(known.values()) if not (m.get("preset") or m.get("router"))
    }


def _plugin_base_options() -> list:
    """The choices of a MODEL_BASE_... valve."""
    bases = _plugin_known_bases()
    return [{"value": "", "label": "Automatic"}] + [
        {"value": i, "label": f"{bases[i].get('name') or i} ({i})"} for i in sorted(bases)
    ]


async def _plugin_bases() -> dict:
    """The models a model can be based on. Open-WebUI lists its models when a page first asks, so
    after a restart this asks the providers. Empty when they give none (yet)."""
    known = _plugin_known_bases()
    app = getattr(_sys.modules.get("open_webui.main"), "app", None)
    if known or app is None:
        return known
    from fastapi import Request
    from open_webui.utils.models import get_all_base_models

    scope = {
        "type": "http",
        "asgi.version": "3.0",
        "asgi.spec_version": "2.0",
        "method": "GET",
        "path": "/internal",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 0),
        "server": ("127.0.0.1", 80),
        "scheme": "http",
        "app": app,
    }
    return {m["id"]: m for m in await get_all_base_models(Request(scope))}


def _plugin_model_matches(pattern: str, model_id: str) -> bool:
    """Whether `prefer` pattern matches the id, or what follows a provider's prefix in it
    (`openrouter.anthropic/claude-x` matches `claude-*`)."""
    import fnmatch

    names = [model_id] + [model_id[i + 1 :] for i, c in enumerate(model_id) if c in "./"]
    return any(fnmatch.fnmatchcase(n.lower(), pattern.lower()) for n in names)


async def _plugin_pick_base(item: dict, chosen: str, current, notes: list):
    """The base model for `item`: the admin's choice (a valve), else the one it has, else the
    first of `prefer` the instance has, else the instance's default model. None while there is
    none. A base once picked stays: another would change cost and answers without a word."""
    bases = await _plugin_bases()

    def has(model_id):
        # Ollama lists `llama3` as `llama3:latest`.
        return model_id in bases or f"{model_id}:latest" in bases

    if chosen:
        if has(chosen):
            return chosen
        if bases:
            notes.append(f"its valve names the base model {chosen!r}, which this instance has not")
        return current
    if current:
        if bases and not has(current):
            notes.append(f"its base model {current!r} is not available now; kept")
        return current
    from open_webui.models.config import Config
    from open_webui.models.models import Models

    rows = {m.id: m for m in await Models.get_all_models() if not m.base_model_id}
    default_meta = await Config.get("models.default_metadata", {}) or {}
    default_caps = default_meta.get("capabilities") or {}
    base = item["base"]

    def usable(model_id):
        row = rows.get(model_id)
        meta = row.meta.model_dump() if row else {}
        if row and (not row.is_active or meta.get("hidden")):
            return False
        # Open-WebUI takes a capability nobody set as present, so only a "no" rules a model out.
        caps = {**default_caps, **(meta.get("capabilities") or {})}
        return all(caps.get(need) is not False for need in base["needs"])

    usable_ids = [i for i in bases if usable(i)]
    for pattern in base["prefer"]:
        for model_id in usable_ids:
            if _plugin_model_matches(pattern, model_id):
                return model_id
    if not base["required"]:
        for model_id in str(await Config.get("ui.default_models") or "").split(","):
            if model_id.strip() in usable_ids:
                return model_id.strip()
    notes.append(
        "not installed yet: "
        + (
            "no base model fits. Choose one in the function's valves "
            f"({_plugin_base_valve(item['id'])})"
            if bases
            else "Open-WebUI lists no models yet"
        )
    )
    return None


def _plugin_base_valve(model_id: str) -> str:
    return "MODEL_BASE_" + model_id.upper().replace("-", "_")


def _plugin_knowledge_valve(model_id: str) -> str:
    return "MODEL_KNOWLEDGE_" + model_id.upper().replace("-", "_")


def _plugin_uses(function_id: str, item: dict) -> dict:
    """{function id: its `uses:` entry}, with `self` as this function."""
    return {function_id if u["plugin"] == "self" else u["plugin"]: u for u in item["uses"]}


async def _plugin_find_knowledge(wanted: str, notes: list):
    """The knowledge base with this id, else the one with this name. Names are not unique: a
    public one wins. A private one counts only when an admin owns it, since a model shows what it
    has to everyone who may use the model. None, with a note, when none or several are left."""
    from open_webui.models.knowledge import Knowledge, Knowledges
    from open_webui.models.users import Users
    from sqlalchemy import select

    row = await Knowledges.get_knowledge_by_id(wanted)
    if row is not None:
        return row

    async def read(db):
        return (await db.execute(select(Knowledge.id).where(Knowledge.name == wanted))).all()

    rows = [await Knowledges.get_knowledge_by_id(r[0]) for r in await _plugin_db(read)]
    rows = [r for r in rows if r is not None]
    found = [
        r
        for r in rows
        if any(_plugin_grant(g) == ("user", "*", "read") for g in r.access_grants or [])
    ]
    if not found:
        for r in rows:
            owner = await Users.get_user_by_id(r.user_id)
            if owner is not None and owner.role == "admin":
                found.append(r)
    if len(found) == 1:
        return found[0]
    if found:
        notes.append(
            f"{len(found)} knowledge bases have the name {wanted!r}; left out. Use the id of one: "
            + ", ".join(sorted(r.id for r in found))
        )
    elif rows:
        notes.append(
            f"the knowledge base {wanted!r} is private to a user who is not an admin; left out. "
            "Make it public, or use its id"
        )
    else:
        notes.append(f"knowledge base {wanted!r} is not on this instance; left out until it is")
    return None


async def _plugin_model_refs(function_id: str, item: dict, valve: str, notes: list):
    """What the model refers to on this instance now: ({meta key: [ids]}, {knowledge id: entry},
    [what a `required:` plugin lacks]). Found by the marks each plugin's runtime leaves, so what
    a plugin has not installed (yet) is not there."""
    import os

    from open_webui.models.functions import Functions
    from open_webui.models.skills import Skill
    from open_webui.models.tools import Tool
    from sqlalchemy import select

    async def read(db):
        tools = (await db.execute(select(Tool.id, Tool.meta))).all()
        skills = (await db.execute(select(Skill.id, Skill.meta))).all()
        return [(r[0], r[1] or {}) for r in tools], [(r[0], r[1] or {}) for r in skills]

    tools, skills = await _plugin_db(read)
    refs = {"toolIds": [], "skillIds": [], "filterIds": [], "actionIds": []}
    lacking = []
    for plugin, use in _plugin_uses(function_id, item).items():
        function = await Functions.get_function_by_id(plugin)
        active = function is not None and function.is_active
        has = {
            "tools": [
                i
                for i, meta in tools
                if active and (meta.get("manifest") or {}).get("parent_function_id") == plugin
            ],
            "skills": [
                i for i, meta in skills if active and _PLUGIN_TAG + plugin in (meta.get("tags") or [])
            ],
        }
        attachable = active and function.type in ("filter", "action")
        named = any(use.get(kind) is not None for kind in ("tools", "skills", "function"))
        found = attachable and (use.get("function") is True or not named)
        if use.get("function") is True and not attachable:
            lacking.append((plugin, use, "its filter or action"))
        for kind, key in (("tools", "toolIds"), ("skills", "skillIds")):
            wanted = use.get(kind) if named else has[kind]
            for i in sorted(wanted or []):
                if i in has[kind]:
                    refs[key].append(i)
                    found = True
                else:
                    lacking.append((plugin, use, f"{kind[:-1]} {i!r}"))
        if not found and not named:
            lacking.append((plugin, use, "anything to use"))
        if attachable and (use.get("function") is True or not named) and not function.is_global:
            refs["filterIds" if function.type == "filter" else "actionIds"].append(plugin)
    knowledge = {}
    ids = [
        k if isinstance(k, str) else (os.environ.get(k["env"]) or k["default"] or "")
        for k in item["knowledge"]
    ]
    unset = [k["env"] for k, i in zip(item["knowledge"], ids) if not i]
    if unset:
        notes.append(f"no knowledge base: the environment does not set {', '.join(unset)}")
    for i in [i.strip() for i in ids + str(valve or "").split(",") if i.strip()]:
        row = await _plugin_find_knowledge(i, notes)
        if row is None:
            continue
        knowledge[row.id] = {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "type": "collection",
        }
    return refs, knowledge, [f"{p}: {what}" for p, use, what in lacking if use["required"]]


def _plugin_merge_ids(current, recorded, wanted) -> tuple:
    """(the ids to store, those of them that are the plugin's). What the plugin wrote before and
    no longer wants goes; what a person added stays, and stays theirs."""
    kept = [i for i in current if i in wanted or i not in recorded]
    added = [i for i in wanted if i not in current]
    return kept + added, [i for i in wanted if i in recorded or i in added]


def _plugin_merge_map(current: dict, recorded, wanted: dict) -> dict:
    kept = {k: v for k, v in current.items() if k in wanted or k not in recorded}
    return {**kept, **wanted}


def _plugin_model_digest(name, params, meta, own: dict) -> str:
    """The SHA-256 of what the plugin owns of a model as it is stored: the values of the keys
    that `own` (its mark) lists."""
    caps = meta.get("capabilities") or {}
    return _plugin_hash(
        [
            name,
            {k: params.get(k) for k in own.get("params") or []},
            {k: meta.get(k) for k in own.get("meta") or []},
            {k: caps.get(k) for k in own.get("capabilities") or []},
        ]
    )


def _plugin_model_content(function_id: str, item: dict, model, refs: dict, knowledge: dict):
    """(params, meta) to store: the plugin's part laid over what the model has, with its mark."""
    params = model.params.model_dump() if model else {}
    meta = model.meta.model_dump() if model else {}
    before = meta.get(_PLUGIN_ARTIFACT_META) or {}
    own = {"parent_function_id": function_id, "refs": {}}
    if before.get("paused"):
        own["paused"] = True
    recorded = before.get("refs") or {}

    params = _plugin_merge_map(params, before.get("params") or [], item["params"])
    own["params"] = sorted(item["params"])
    meta = _plugin_merge_map(meta, before.get("meta") or [], item["meta"])
    own["meta"] = sorted(item["meta"])
    caps = _plugin_merge_map(
        meta.get("capabilities") or {}, before.get("capabilities") or [], item["capabilities"]
    )
    own["capabilities"] = sorted(item["capabilities"])
    if caps or meta.get("capabilities"):
        meta["capabilities"] = caps

    tags = [t["name"] for t in meta.get("tags") or []]
    tags, own["tags"] = _plugin_merge_ids(tags, before.get("tags") or [], item["tags"])
    if tags or meta.get("tags"):
        meta["tags"] = [{"name": t} for t in tags]
    for key, wanted in refs.items():
        ids, own["refs"][key] = _plugin_merge_ids(
            meta.get(key) or [], recorded.get(key) or [], wanted
        )
        if ids or meta.get(key):
            meta[key] = ids

    entries = meta.get("knowledge") or []
    by_id = {e["id"]: e for e in entries if isinstance(e, dict) and e.get("id")}
    ids, mine = _plugin_merge_ids(list(by_id), recorded.get("knowledge") or [], list(knowledge))
    own["refs"]["knowledge"] = mine
    other = [e for e in entries if not (isinstance(e, dict) and e.get("id"))]
    if ids or entries:
        meta["knowledge"] = other + [knowledge[i] if i in mine else by_id[i] for i in ids]
    own[_PLUGIN_DIGEST] = _plugin_model_digest(item["name"], params, meta, own)
    meta[_PLUGIN_ARTIFACT_META] = own
    return params, meta


async def _plugin_model_access(model, notes: list) -> None:
    """Note what a user of a public model cannot reach: Open-WebUI refuses a model whose base the
    user may not use, and leaves out a tool or skill. This never widens anyone's access."""
    from open_webui.models.models import Models
    from open_webui.models.skills import Skills
    from open_webui.models.tools import Tools

    def public(row):
        return any(_plugin_grant(g) == ("user", "*", "read") for g in row.access_grants or [])

    if not public(model):
        return
    try:
        from open_webui.env import BYPASS_MODEL_ACCESS_CONTROL as open_to_all
    except ImportError:
        open_to_all = False
    base = await Models.get_model_by_id(model.base_model_id)
    if not open_to_all and (base is None or not public(base)):
        notes.append(
            f"every user may read it, but not its base model {model.base_model_id!r}: only those "
            "who may use the base can use it"
        )
    refs = model.meta.model_dump()[_PLUGIN_ARTIFACT_META]["refs"]
    for kind, key, get in (
        ("tool", "toolIds", Tools.get_tool_by_id),
        ("skill", "skillIds", Skills.get_skill_by_id),
    ):
        for i in refs.get(key) or []:
            row = await get(i)
            if row is not None and not public(row):
                notes.append(f"every user may read it, but not its {kind} {i!r}")


async def _plugin_install_model(function, item: dict, valves: dict, notes: list) -> None:
    from open_webui.models.models import ModelForm, ModelMeta, ModelParams, Models

    model = await Models.get_model_by_id(item["id"])
    before = (model.meta.model_dump().get(_PLUGIN_ARTIFACT_META) or {}) if model else {}
    if model is not None and before.get("parent_function_id") != function.id:
        notes.append("a model with this id exists and is not this plugin's; left alone")
        return
    refs, knowledge, lacking = await _plugin_model_refs(
        function.id, item, valves["knowledge"].get(item["id"]), notes
    )
    if lacking:
        notes.append(
            f"{'switched off' if model else 'not installed'} until what it requires is there "
            f"({'; '.join(lacking)})"
        )
        if model is None:
            return
    if model is None and item["id"] in await _plugin_bases():
        notes.append("a provider has a model with this id; not installed")
        return
    base = await _plugin_pick_base(
        item, valves["bases"].get(item["id"]) or "", model and model.base_model_id, notes
    )
    if base is None:
        return
    params, meta = _plugin_model_content(function.id, item, model, refs, knowledge)
    own = meta[_PLUGIN_ARTIFACT_META]
    switch = {}
    if model is not None:
        # Off while something required is missing. Only a model this switched off comes back on:
        # one the admin switched off stays off.
        if lacking and model.is_active:
            own["paused"], switch = True, {"is_active": False}
        elif not lacking and own.pop("paused", False):
            switch = {"is_active": True}
    form = ModelForm(
        id=item["id"],
        name=item["name"],
        base_model_id=base,
        params=ModelParams(**params),
        meta=ModelMeta(**meta),
        commit_message=f"owpp: installed by the function {function.id}",
        access_grants=_plugin_public_read() if item["access"] == "public" else [],
        **switch,
    )
    if model is None:
        try:
            model = await Models.insert_new_model(form, function.user_id)
        except Exception:
            # Another worker of this server may have installed it at the same moment.
            if await Models.get_model_by_id(item["id"]) is None:
                raise
            return
        _plog.info("plugin %s: installed model %r on %r", function.id, item["id"], base)
    elif (model.name, model.base_model_id, model.params, model.meta) != (
        form.name,
        form.base_model_id,
        form.params,
        form.meta,
    ) or switch:
        edited = _plugin_model_digest(
            model.name, model.params.model_dump(), model.meta.model_dump(), before
        )
        if edited != before.get(_PLUGIN_DIGEST) and edited != own[_PLUGIN_DIGEST]:
            _plog.warning(
                "plugin %s: model %r was changed in Open-WebUI since the function installed it; "
                "what the plugin sets is put back. The change is in the model's history",
                function.id,
                item["id"],
            )
        # An update leaves the access grants as they are.
        model = await Models.update_model_by_id(item["id"], form, user_id=function.user_id)
        _plog.info("plugin %s: updated model %r", function.id, item["id"])
    if model is not None:
        await _plugin_model_access(model, notes)


async def _plugin_prune_models(function_id: str, keep) -> None:
    """Delete this function's models whose ids are not in `keep`."""
    try:
        from open_webui.models.models import Model, Models
    except ImportError:
        return
    for model_id in await _plugin_owned_rows(function_id, Model):
        if model_id not in keep:
            await Models.delete_model_by_id(model_id)
            _plog.info("plugin %s: removed model %r", function_id, model_id)


async def _plugin_install_models(function, valves: dict) -> None:
    """Install and update the plugin's models. What is wrong with one is logged once, when it
    starts, since this also runs when another plugin changes and every few minutes."""
    models = _PLUGIN.get("models") or []
    await _plugin_prune_models(function.id, keep={item["id"] for item in models})
    state = _plugin_state(function.id)
    told = getattr(state, "told", {})
    state.told = {}
    for item in models:
        notes = []
        try:
            await _plugin_install_model(function, item, valves, notes)
        except Exception as error:  # the plugin's other models still get their turn
            notes.append(f"could not be written: {error!r}")
        state.told[item["id"]] = notes
        for note in notes:
            if note not in told.get(item["id"], []):
                _plog.warning("plugin %s: model %r: %s", function.id, item["id"], note)


async def _plugin_refresh_models() -> None:
    """Bring only the models up to date: another plugin, a base model or a knowledge base came
    or went. Never raises."""
    function_id = PLUGIN_FUNCTION_ID
    try:
        from open_webui.models.functions import Functions

        function = await Functions.get_function_by_id(function_id)
        if function is None or not function.is_active:
            return
        valves = await _plugin_valves(function_id)
        if valves["models"]:
            await _plugin_install_models(function, valves)
            await _plugin_share(function_id, valves)
    except Exception:
        _plog.exception("plugin %s: could not update its models", function_id)


def _plugin_uses_plugin(other: str) -> bool:
    return any(u["plugin"] == other for m in _PLUGIN.get("models") or [] for u in m["uses"])


async def _plugin_peer_synced(other: str) -> None:
    if _plugin_uses_plugin(other):
        await _plugin_locked(PLUGIN_FUNCTION_ID, _plugin_refresh_models)


async def _plugin_locked(function_id: str, work) -> None:
    """One sync of a function at a time: one can start while another waits for a provider."""
    state = _plugin_state(function_id)
    if getattr(state, "lock", None) is None:
        state.lock = _asyncio.Lock()
    lock = state.lock
    await lock.acquire()
    try:
        await work()
    finally:
        lock.release()


def _plugin_announce(function_id: str) -> None:
    """Tell the other plugins in this process that this one's tools and skills are installed (or
    gone), so a model that uses them follows. Open-WebUI has no event for it, and its events
    about a function come before the function's runtime has acted."""
    for key, state in list(_sys.modules.items()):
        told = getattr(state, "peer_synced", None) if key.startswith("_plugin_runtime_") else None
        if told is not None and key != f"_plugin_runtime_{function_id}":
            _plugin_task(told(function_id))


_plugin_tasks = set()  # asyncio keeps no strong reference to a task


def _plugin_task(work) -> None:
    task = _asyncio.get_running_loop().create_task(work)
    _plugin_tasks.add(task)
    task.add_done_callback(_plugin_tasks.discard)


_PLUGIN_MODELS_EVERY = 300  # seconds
_PLUGIN_MODELS_RETRY = 30  # while a model waits for something


async def _plugin_watch_models(function_id: str, token) -> None:
    """Look again now and then, for what sends no event here: another worker's change, a plugin
    built by an older owpp, a provider that was down at startup. Ends when a newer copy of this
    module took over, or the function is deleted."""
    from open_webui.models.functions import Functions

    state = _plugin_state(function_id)
    while True:
        waiting = any(getattr(state, "told", {}).values())
        await _asyncio.sleep(_PLUGIN_MODELS_RETRY if waiting else _PLUGIN_MODELS_EVERY)
        if state.watch is not token:
            return
        try:
            if await Functions.get_function_by_id(function_id) is None:
                return
        except Exception:
            continue  # the database is busy: next time
        await _plugin_locked(function_id, _plugin_refresh_models)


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
        subject, name = (get("subject") or {}).get("id"), get("event")
        if subject != self.function_id:
            if _PLUGIN.get("models") and (
                name in _PLUGIN_MODEL_EVENTS or name in _PLUGIN_EVENTS and _plugin_uses_plugin(subject)
            ):
                await _plugin_locked(self.function_id, _plugin_refresh_models)
            return
        if name not in _PLUGIN_EVENTS:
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
        state.peer_synced = state.watch = None
        if _PLUGIN.get("models"):
            state.peer_synced = _plugin_peer_synced
            state.watch = token = object()
            _plugin_task(_plugin_watch_models(function_id, token))
    elif PLUGIN_TOOL_ID:
        loop.create_task(_plugin_check_parent())


if _logging is not None:  # not in the tool sandbox
    _plugin_start()
