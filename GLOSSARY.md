# Open-WebUI Plugin Protocol

A plugins folder in git, bundled into the single-file functions Open-WebUI stores and deployed to an instance.

## Language

### Code taken from git

**Pin**:
The one commit a plugin's `source:` takes its code at. Only a reviewed change to `plugin.yaml` moves it.
_Avoid_: lock, version, ref

**Follows**:
What `owpp pull` moves a pin to the latest commit of: a branch, a tag, the default branch, or nothing.
_Avoid_: tracks

**Sources**:
Everything one run reads from git for its plugins: the files each `source:` names, at pinned commits, each read once and fetched only when `.owpp/` does not hold it; also the commit a branch or tag points at, and which of the two a name is.
_Avoid_: remote, checkout

**Resolved plugin**:
A plugin folder with its `source:` applied: the folder that is bundled, its merged manifest, its files and the commits they were pinned to.
_Avoid_: upstream root, plugin root

**`.owpp/`**:
The folder in a project where owpp keeps what it takes from git: the store (upstream files, by repository and commit) and the modules (each whole plugin from git, as it is bundled). Never committed.
_Avoid_: cache, vendor folder, owpp_modules

### Bundling

**Build**:
A folder `owpp build` writes: each plugin's bundle and what the deploy needs besides the code, made by one owpp version, deployed elsewhere with `owpp deploy --from`. Generated, never committed.
_Avoid_: artifact, package, dist

**Base model**:
The provider's model that a workspace model runs on. A plugin says what it prefers and needs; the instance's runtime or an admin picks it.
_Avoid_: preset (that is the workspace model), upstream model

**Library**:
Built-in code owpp links into a plugin's bundle, asked for with `include:` or turned on by what the plugin holds (a `static/` folder, a `config.yaml`). A plugin imports its names from `owpp.lib`.
_Avoid_: lib, mixin, include

**Guide**:
The comments at the top of a bundle that say what the file is, what its parts are and what to search for. owpp writes it from the finished bundle; import and the comparison leave it out.
_Avoid_: header (that is the docstring), manual, README

**Flattening**:
What the bundler does to a plugin's files, written as ordinary Python: it inlines `shared.py` (or the files of `shared/` and `events/` that are imported) and the libraries above `function.py` (or `tool.py`) and removes the imports of them, so they become the one module Open-WebUI stores.
_Avoid_: concatenation, inlining

**Stub tool**:
The tool Open-WebUI installs for a `sandbox: true` tool, and for a `sandbox: auto` tool while the tool sandbox is on: written from `tool.py`, with the same methods, parameters and docstrings, each answering that its call is recorded. The function makes the call with the real `tool.py`.
_Avoid_: proxy tool, fake tool

**Unbundling**:
What `owpp import` does to a function's code: owpp's libraries, the data they carry and the runtime come back out as `include:`, files and the tool and skills, and the Shared Assets Protocol's byte-identical blocks as `include:`, leaving the plugin's own code. Bundling the result gives the same function again.
_Avoid_: decompiling, extracting

**Library catalogue**:
The list of every library with what it pulls in, what turns it on and what data it carries.
_Avoid_: LIBS, library table

**Comparison**:
What changed between two copies of a function's code, compared as Open-WebUI stores them: the function, its tool and each skill, each with its old and new version.
_Avoid_: diff

### Testing

**Test harness**:
What a plugin's unit tests run against: the real Open-WebUI's code in the test process, with a fresh database, a fake model and a record of what was sent.
_Avoid_: mock Open-WebUI, mock
