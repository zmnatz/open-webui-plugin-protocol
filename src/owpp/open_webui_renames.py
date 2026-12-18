"""What Open-WebUI renamed or removed, for `owpp check` to name and `owpp migrate` to rewrite.

The tables come from a diff of Open-WebUI 0.13.5 and 0.14.0, of 0.14.0 and 0.14.1, and of 0.14.1
and 0.14.2 (the names each module defines, the signatures, the config keys and the routes). 0.14.3 adds names and removes none. A `Rename` with `by_hand` has no 1:1 replacement:
`owpp migrate` leaves it, and `owpp check` reports it with the reason. Each other rename keeps the
call's meaning, with the keyword arguments it renamed.

The events Open-WebUI renamed are in owpp.events.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

RENAMED_IN = "0.14.3"  # the Open-WebUI version these tables lead to


@dataclass(frozen=True)
class Rename:
    """Where an old name is now: `module`, and `name` (None for a module). `keywords` maps the
    old keyword arguments to the new ones. `by_hand`: why `owpp migrate` cannot change it."""

    module: str
    name: str | None = None
    keywords: dict[str, str] = field(default_factory=dict)
    by_hand: str | None = None


# A module Open-WebUI renamed: each name in it that `NAMES` does not list keeps its name.
MODULES = {"open_webui.tasks": "open_webui.runs"}

_RUN = {"task_id": "run_id"}
_TASKS = "open_webui.tasks"
_RUNS = "open_webui.runs"
_ROUTER = "open_webui.routers.tasks"
_SYSTEM = "open_webui.routers.system_model"
_BUILTIN = "open_webui.tools.builtin"


def _same(module: str, names: str) -> dict[tuple[str, str], Rename]:
    return {(module, n): Rename(_SYSTEM, n) for n in names.split()}


def _builtin(new: str, extra: str = "") -> Rename:
    return Rename(
        _BUILTIN,
        new,
        by_hand=f"Open-WebUI merged it into the built-in tool `{new}`, which takes other "
        f"arguments{extra}",
    )


NAMES: dict[tuple[str, str], Rename] = {
    # open_webui.tasks became open_webui.runs: a chat's reply is a run.
    (_TASKS, "REDIS_TASKS_KEY"): Rename(_RUNS, "REDIS_RUNS_KEY"),
    (_TASKS, "REDIS_ITEM_TASKS_KEY"): Rename(_RUNS, "REDIS_ITEM_RUNS_KEY"),
    (_TASKS, "redis_task_command_listener"): Rename(_RUNS, "redis_run_command_listener"),
    (_TASKS, "redis_task_heartbeat"): Rename(_RUNS, "redis_run_heartbeat"),
    (_TASKS, "redis_save_task"): Rename(_RUNS, "redis_save_run", _RUN),
    (_TASKS, "redis_cleanup_task"): Rename(_RUNS, "redis_cleanup_run", _RUN),
    (_TASKS, "redis_list_tasks"): Rename(_RUNS, "redis_list_runs"),
    (_TASKS, "cleanup_task"): Rename(_RUNS, "cleanup_run", _RUN),
    (_TASKS, "create_task"): Rename(_RUNS, "create_run", _RUN),
    (_TASKS, "list_tasks"): Rename(_RUNS, "list_runs"),
    (_TASKS, "list_task_ids_by_item_id"): Rename(_RUNS, "list_run_ids_by_item_id"),
    (_TASKS, "save_response_stream"): Rename(_RUNS, "save_response_stream", _RUN),
    (_TASKS, "append_response_stream"): Rename(
        _RUNS,
        "append_response_stream",
        by_hand="it takes a list of `events` in place of the text `delta`",
    ),
    (_TASKS, "clear_response_stream"): Rename(_RUNS, "clear_response_stream", _RUN),
    (_TASKS, "stop_task"): Rename(_RUNS, "stop_run", _RUN),
    (_TASKS, "stop_item_tasks"): Rename(_RUNS, "stop_item_runs"),
    (_TASKS, "has_active_tasks"): Rename(_RUNS, "has_active_runs"),
    # The Task Model became the System Model, with its router. open_webui.routers.tasks is
    # now the router of the tasks in project folders.
    **_same(
        _ROUTER,
        "get_config_values config_updates generate_title generate_follow_ups generate_chat_tags "
        "generate_image_prompt generate_queries generate_autocompletion generate_emoji "
        "generate_moa_response",
    ),
    (_ROUTER, "TASK_CONFIG_KEYS"): Rename(_SYSTEM, "SYSTEM_MODEL_CONFIG_KEYS"),
    (_ROUTER, "apply_task_model_params"): Rename(
        _SYSTEM, "apply_system_model_params", {"task_model_id": "system_model_id"}
    ),
    (_ROUTER, "get_task_model_generation_config"): Rename(
        _SYSTEM, "get_system_model_generation_config"
    ),
    (_ROUTER, "get_task_config"): Rename(_SYSTEM, "get_system_model_config"),
    (_ROUTER, "update_task_config"): Rename(_SYSTEM, "update_system_model_config"),
    (_ROUTER, "TaskConfigForm"): Rename(
        _SYSTEM,
        "SystemModelConfigForm",
        {
            "TASK_MODEL": "SYSTEM_MODEL",
            "TASK_MODEL_EXTERNAL": "SYSTEM_MODEL_EXTERNAL",
            "TASK_MODEL_PARAMS": "SYSTEM_MODEL_PARAMS",
        },
    ),
    ("open_webui.utils.task", "get_task_model_id"): Rename(
        "open_webui.utils.task",
        "get_system_model_id",
        {"task_model": "system_model", "task_model_external": "system_model_external"},
    ),
    ("open_webui.utils.plugin", "replace_imports"): Rename(
        "open_webui.utils.plugin", "upgrade_source"
    ),
    # Built-in tools: three kept their arguments, the others were merged.
    (_BUILTIN, "view_channel_thread"): Rename(
        _BUILTIN, "view_channel_message", {"parent_message_id": "message_id"}
    ),
    (_BUILTIN, "view_knowledge_file"): Rename(_BUILTIN, "view_file"),
    (_BUILTIN, "calculate_timestamp"): Rename(_BUILTIN, "get_current_timestamp"),
    (_BUILTIN, "edit_image"): _builtin("generate_image", ", with `image_urls`"),
    (_BUILTIN, "list_knowledge_bases"): _builtin("search_knowledge_bases", ", with an empty query"),
    **{
        (_BUILTIN, old): _builtin("update_memory")
        for old in ("add_memory", "replace_memory_content", "delete_memory")
    },
    **{(_BUILTIN, old): _builtin("manage_note") for old in ("write_note", "replace_note_content")},
    **{(_BUILTIN, old): _builtin("manage_task") for old in ("create_tasks", "update_task")},
    **{
        (_BUILTIN, old): _builtin("manage_automation")
        for old in (
            "create_automation",
            "update_automation",
            "toggle_automation",
            "delete_automation",
        )
    },
    **{
        (_BUILTIN, old): _builtin("manage_calendar_event")
        for old in ("create_calendar_event", "update_calendar_event", "delete_calendar_event")
    },
    # 0.14.1
    (_BUILTIN, "create_tool"): _builtin(
        "manage_tool", ', with `method="create"`, the `id`, and the rest in `tool`'
    ),
    (_BUILTIN, "view_note"): _builtin("manage_note", ', with `method="view"`'),
    ("open_webui.env", "ENABLE_ORJSON"): Rename("open_webui.env", "ENABLE_JITER"),
    ("open_webui.models.notes", "PinnedNote"): Rename(
        "open_webui.models.pins",
        "ResourcePin",
        by_hand="one table pins every kind of resource now, through `Pins`",
    ),
    ("open_webui.models.folders", "SharedFolderResponse"): Rename(
        "open_webui.models.folders",
        "FolderNameIdResponse",
        by_hand="`GET /api/v1/folders/` lists shared folders too, with `write_access` in place of "
        "`permission`",
    ),
    # 0.14.2: a session refactor. The settings keys `auth.jwt_expiry` and `auth.session_expiry`
    # keep their names; only the config names changed.
    ("open_webui.config", "JWT_EXPIRES_IN"): Rename("open_webui.config", "BROWSER_SESSION_MAX_AGE"),
    ("open_webui.config", "SESSION_EXPIRES_IN"): Rename("open_webui.config", "SESSION_MAX_AGE"),
    ("open_webui.utils.oauth", "JWT_EXPIRES_IN"): Rename(
        "open_webui.config", "BROWSER_SESSION_MAX_AGE"
    ),
    ("open_webui.routers.auths", "create_token"): Rename("open_webui.utils.auth", "create_token"),
    ("open_webui.routers.auths", "parse_duration"): Rename(
        "open_webui.utils.misc", "parse_duration"
    ),
    ("open_webui.routers.auths", "WEBUI_AUTH_COOKIE_SAME_SITE"): Rename(
        "open_webui.env", "WEBUI_AUTH_COOKIE_SAME_SITE"
    ),
    ("open_webui.routers.auths", "WEBUI_AUTH_COOKIE_SECURE"): Rename(
        "open_webui.env", "WEBUI_AUTH_COOKIE_SECURE"
    ),
    ("open_webui.routers.auths", "invalidate_token"): Rename(
        "open_webui.utils.auth",
        "revoke_session",
        by_hand="it takes a session id and a user id, in place of a request and a token",
    ),
    ("open_webui.utils.auth", "parse_duration"): Rename("open_webui.utils.misc", "parse_duration"),
    ("open_webui.utils.auth", "REDIS_KEY_PREFIX"): Rename("open_webui.env", "REDIS_KEY_PREFIX"),
    ("open_webui.utils.auth", "invalidate_token"): Rename(
        "open_webui.utils.auth",
        "revoke_session",
        by_hand="it takes a session id and a user id, in place of a request and a token",
    ),
    ("open_webui.utils.auth", "is_valid_token"): Rename(
        "open_webui.utils.auth",
        "get_token_user",
        by_hand="it returns the user or None, and takes `via_cookie=True` for a browser session",
    ),
    ("open_webui.routers.sessions", "ALGORITHM"): Rename("open_webui.utils.auth", "ALGORITHM"),
    ("open_webui.routers.sessions", "SESSION_SECRET"): Rename(
        "open_webui.utils.auth", "SESSION_SECRET"
    ),
    ("open_webui.routers.sessions", "Config"): Rename("open_webui.models.config", "Config"),
    ("open_webui.routers.sessions", "get_token_user"): Rename(
        "open_webui.utils.auth", "get_token_user"
    ),
    ("open_webui.routers.sessions", "parse_duration"): Rename(
        "open_webui.utils.misc", "parse_duration"
    ),
    ("open_webui.routers.sessions", "idle_expiry"): Rename(
        "open_webui.utils.sessions", "session_expiry"
    ),
    ("open_webui.routers.mfa", "SessionUserResponse"): Rename(
        "open_webui.models.auths", "SessionUserResponse"
    ),
    ("open_webui.routers.notes", "AccessGrantModel"): Rename(
        "open_webui.models.access_grants", "AccessGrantModel"
    ),
    ("open_webui.routers.notes", "note_rooms"): Rename("open_webui.socket.main", "note_rooms"),
    ("open_webui.routers.notes", "leave_room_for_users"): Rename(
        "open_webui.socket.main", "leave_room_for_users"
    ),
    ("open_webui.routers.notes", "leave_note_rooms_for_revoked_users"): Rename(
        "open_webui.socket.main",
        "refresh_access",
        by_hand="it takes `note:<id>` and refreshes the note's rooms on every worker",
    ),
    ("open_webui.routers.artifacts", "leave_room_for_users"): Rename(
        "open_webui.socket.main", "leave_room_for_users"
    ),
    ("open_webui.routers.artifacts", "emit_to_artifact"): Rename(
        "open_webui.utils.artifacts", "emit_to_artifact"
    ),
    ("open_webui.routers.canvases", "leave_room_for_users"): Rename(
        "open_webui.socket.main", "leave_room_for_users"
    ),
    ("open_webui.routers.canvases", "sio"): Rename("open_webui.socket.main", "sio"),
    ("open_webui.routers.machines", "ADMIN_API_PATHS"): Rename(
        "open_webui.routers.machines", "BLOCKED_PATHS"
    ),
    ("open_webui.functions", "Models"): Rename("open_webui.models.models", "Models"),
    ("open_webui.utils.chat", "Models"): Rename("open_webui.models.models", "Models"),
    ("open_webui.routers.audio.realtime", "Models"): Rename("open_webui.models.models", "Models"),
    ("open_webui.socket.main", "refresh_chat_access"): Rename(
        "open_webui.socket.main",
        "refresh_access",
        by_hand="it takes `chat:<id>` or None, in place of a chat id",
    ),
    ("open_webui.socket.main", "refresh_note_access"): Rename(
        "open_webui.socket.main",
        "refresh_access",
        by_hand="it takes `note:<id>` or None, in place of a note id",
    ),
}

# The settings Open-WebUI renamed: the `RAG_` ones dropped the prefix, the Task Model became the
# System Model. Each new name reads the old environment variable when the new one is not set.
_CONFIG_RENAMES = """
RAG_TOP_K RETRIEVAL_TOP_K
RAG_TOP_K_RERANKER RERANKING_TOP_K
RAG_RELEVANCE_THRESHOLD RETRIEVAL_RELEVANCE_THRESHOLD
RAG_HYBRID_BM25_WEIGHT HYBRID_SEARCH_BM25_WEIGHT
ENABLE_RAG_HYBRID_SEARCH ENABLE_HYBRID_SEARCH
ENABLE_RAG_HYBRID_SEARCH_ENRICHED_TEXTS ENABLE_HYBRID_SEARCH_ENRICHED_TEXTS
RAG_FULL_CONTEXT RETRIEVAL_FULL_CONTEXT
RAG_FULL_TEXT_THRESHOLD FULL_TEXT_THRESHOLD
RAG_FULL_TEXT_THRESHOLD_TYPE FULL_TEXT_THRESHOLD_TYPE
RAG_FILE_MAX_COUNT FILE_MAX_COUNT
RAG_FILE_MAX_SIZE FILE_MAX_SIZE
RAG_FILE_CONTENT_SEARCH_MAX_CHARS FILE_CONTENT_SEARCH_MAX_CHARS
RAG_ALLOWED_FILE_EXTENSIONS ALLOWED_FILE_EXTENSIONS
RAG_EMBEDDING_ENGINE EMBEDDING_ENGINE
RAG_EMBEDDING_MODEL EMBEDDING_MODEL
RAG_TOKENIZER_MODEL TOKENIZER_MODEL
RAG_EMBEDDING_MODEL_AUTO_UPDATE EMBEDDING_MODEL_AUTO_UPDATE
RAG_EMBEDDING_MODEL_TRUST_REMOTE_CODE EMBEDDING_MODEL_TRUST_REMOTE_CODE
RAG_EMBEDDING_BATCH_SIZE EMBEDDING_BATCH_SIZE
RAG_EMBEDDING_CONCURRENT_REQUESTS EMBEDDING_CONCURRENT_REQUESTS
RAG_EMBEDDING_QUERY_PREFIX EMBEDDING_QUERY_PREFIX
RAG_EMBEDDING_CONTENT_PREFIX EMBEDDING_CONTENT_PREFIX
RAG_EMBEDDING_PREFIX_FIELD_NAME EMBEDDING_PREFIX_FIELD_NAME
RAG_RERANKING_ENGINE RERANKING_ENGINE
RAG_RERANKING_MODEL RERANKING_MODEL
RAG_RERANKING_MODEL_AUTO_UPDATE RERANKING_MODEL_AUTO_UPDATE
RAG_RERANKING_MODEL_TRUST_REMOTE_CODE RERANKING_MODEL_TRUST_REMOTE_CODE
RAG_RERANKING_BATCH_SIZE RERANKING_BATCH_SIZE
RAG_EXTERNAL_RERANKER_URL EXTERNAL_RERANKER_URL
RAG_EXTERNAL_RERANKER_API_KEY EXTERNAL_RERANKER_API_KEY
RAG_EXTERNAL_RERANKER_TIMEOUT EXTERNAL_RERANKER_TIMEOUT
RAG_TEXT_SPLITTER TEXT_SPLITTER
DEFAULT_RAG_TEMPLATE DEFAULT_RETRIEVAL_PROMPT_TEMPLATE
RAG_TEMPLATE RETRIEVAL_PROMPT_TEMPLATE
RAG_OPENAI_API_BASE_URL EMBEDDING_OPENAI_API_BASE_URL
RAG_OPENAI_API_KEY EMBEDDING_OPENAI_API_KEY
RAG_AZURE_OPENAI_BASE_URL EMBEDDING_AZURE_OPENAI_BASE_URL
RAG_AZURE_OPENAI_API_KEY EMBEDDING_AZURE_OPENAI_API_KEY
RAG_AZURE_OPENAI_API_VERSION EMBEDDING_AZURE_OPENAI_API_VERSION
RAG_OLLAMA_BASE_URL EMBEDDING_OLLAMA_BASE_URL
RAG_OLLAMA_API_KEY EMBEDDING_OLLAMA_API_KEY
TASK_MODEL SYSTEM_MODEL
TASK_MODEL_EXTERNAL SYSTEM_MODEL_EXTERNAL
TASK_MODEL_PARAMS SYSTEM_MODEL_PARAMS
"""
_ENV_RENAMES = """
RAG_SYSTEM_CONTEXT RETRIEVAL_SYSTEM_CONTEXT
RAG_SOURCE_METADATA_KEYS RETRIEVAL_SOURCE_METADATA_KEYS
RAG_EMBEDDING_TIMEOUT EMBEDDING_TIMEOUT
RAG_METADATA_MAX_VALUE_CHARS VECTOR_METADATA_MAX_VALUE_CHARS
"""
for _module, _table in (("open_webui.config", _CONFIG_RENAMES), ("open_webui.env", _ENV_RENAMES)):
    for _line in _table.split("\n"):
        if _line:
            _old, _new = _line.split()
            NAMES[(_module, _old)] = Rename(_module, _new)

# Methods of an Open-WebUI table, by (module, the table's class or instance, method).
_CHATS = ("ChatTable", "Chats")
_USERS = ("UsersTable", "Users")
_METHODS = {
    ("open_webui.models.chats", _CHATS, "get_chat_tasks_by_id"): Rename(
        "open_webui.models.chats", "get_chat_todos_by_id"
    ),
    ("open_webui.models.chats", _CHATS, "update_chat_tasks_by_id"): Rename(
        "open_webui.models.chats", "update_chat_todos_by_id", {"tasks": "todos"}
    ),
    ("open_webui.models.chats", _CHATS, "filter_task_ids_by_user_id"): Rename(
        "open_webui.models.chats", "filter_run_ids_by_user_id", {"task_ids": "run_ids"}
    ),
    ("open_webui.models.chats", _CHATS, "count_chats_by_folder_id_and_user_id"): Rename(
        "open_webui.models.chats",
        "count_chats_by_folder_ids_and_user_id",
        by_hand="it takes a list of `folder_ids`",
    ),
    ("open_webui.models.users", _USERS, "get_user_api_key_by_id"): Rename(
        "open_webui.models.users",
        "get_user_api_key_hint_by_id",
        by_hand="Open-WebUI keeps only a hash of each API key, and the hint gives its last four "
        "characters",
    ),
    ("open_webui.models.auths", ("AuthsTable", "Auths"), "authenticate_user_by_api_key"): Rename(
        "open_webui.models.users",
        "Users.get_user_by_api_key",
        by_hand="the method moved to another table",
    ),
}
METHODS: dict[tuple[str, str, str], Rename] = {
    (module, owner, method): rename
    for (module, owners, method), rename in _METHODS.items()
    for owner in owners
}

# Settings keys (`task.*` became `system_model.*`), as Open-WebUI renames the stored rows.
_OLD_KEYS = [
    "task.autocomplete.enable",
    "task.autocomplete.input_max_length",
    "task.autocomplete.prompt_template",
    "task.follow_up.enable",
    "task.follow_up.prompt_template",
    "task.image.prompt_template",
    "task.model.default",
    "task.model.external",
    "task.model.params",
    "task.query.prompt_template",
    "task.query.retrieval.enable",
    "task.query.search.enable",
    "task.tags.enable",
    "task.tags.prompt_template",
    "task.title.enable",
    "task.title.prompt_template",
    "task.tools.prompt_template",
    "task.voice.prompt.enable",
    "task.voice.prompt_template",
]
CONFIG_KEYS = {
    old: "system_model." + old.removeprefix("task.model.").removeprefix("task.")
    for old in _OLD_KEYS
}

# The System Model's routes, which moved from /api/v1/tasks/ (now the tasks in project folders).
_SYSTEM_ROUTES = "config|title|follow_up|tags|image_prompt|queries|auto|emoji|moa"
OLD_SYSTEM_PATH = re.compile(rf"/api/v1/tasks/(?=(?:{_SYSTEM_ROUTES})(?:/|\b))")
NEW_SYSTEM_PATH = "/api/v1/system_model/"
# The chat runs API, which changed its responses: no rewrite.
OLD_RUNS_PATH = re.compile(r"/api/tasks(?=/|\?|$|\b)")

# The routes Open-WebUI 0.14.1 removed, and what to do in their place.
REMOVED_PATHS = {
    "/api/v1/folders/shared": (
        re.compile(r"/api/v1/folders/shared(?![\w-])"),
        "by hand, list the folders at `/api/v1/folders/`, which has the shared ones, and read "
        "`write_access` in place of `permission`",
    ),
    "/api/v1/utils/code/format": (
        re.compile(r"/api/v1/utils/code/format(?![\w-])"),
        "Open-WebUI no longer formats code",
    ),
}

# Open-WebUI 0.14.2 keeps a browser's session in an HTTP-only cookie and puts no token in
# localStorage (0.14.1's page read and wrote `localStorage.token` over 2,000 times; 0.14.2's
# not once). A script that reads it to send `Authorization: Bearer` finds nothing. One that sends
# the header only `token ? {...} : {}` falls back to the cookie, and is fine.
LOCAL_TOKEN = r"""localStorage\s*(?:\.\s*getItem\s*\(\s*['"]token['"]\s*\)|\.\s*token\b|\[\s*['"]token['"]\s*\])"""
LOCAL_TOKEN_ADVICE = (
    "by hand, call Open-WebUI's own address with `credentials: 'same-origin'` and no "
    "`Authorization` header: the session cookie is sent with it"
)

# Built-in tools that a model or an integration calls by name.
BUILTIN_TOOLS = {
    old: (rename.name, rename.by_hand is None)
    for (module, old), rename in NAMES.items()
    if module == _BUILTIN
}


def name_rename(module: str, name: str) -> Rename | None:
    """Where `module.name` is now, if Open-WebUI renamed it or its module."""
    if (module, name) in NAMES:
        return NAMES[(module, name)]
    if module in MODULES:
        return Rename(MODULES[module], name)
    return None


def hint(rename: Rename, owner: str | None = None) -> str:
    """What to do about a name that is not there, which Open-WebUI renamed to `rename`. `owner`:
    the table, for a method."""
    if owner is not None:
        where = rename.name if "." in (rename.name or "") else f"{owner}.{rename.name}"
    else:
        where = rename.module + (f".{rename.name}" if rename.name else "")
    if rename.by_hand:
        return f"use `{where}`, by hand: {rename.by_hand}"
    keywords = ", ".join(f"{old}= -> {new}=" for old, new in rename.keywords.items())
    return f"it is `{where}` now{f' ({keywords})' if keywords else ''}: run `owpp migrate`"
