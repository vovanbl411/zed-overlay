"""Fail closed when a Zed Cargo Git dependency snapshot drifts from its ebuild."""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


GIT_CRATES_START = re.compile(r"^declare -A GIT_CRATES=\(\s*$")
GIT_CRATE_ENTRY = re.compile(r"^\s*\[([^][]+)\]='([^']*)'\s*$")
LOCAL_ASSIGNMENT = re.compile(
    r'^\s*local\s+([A-Z][A-Z0-9_]*)="((?:[^"\\]|\\.)*)"\s*$'
)
GIT_CRATE_COMMIT_ASSIGNMENT = re.compile(
    r"^\s*git_crate_commit ([A-Za-z0-9_-]+) ([A-Z][A-Z0-9_]*)\s*$"
)
WEBRTC_COMMIT_ASSIGNMENT = re.compile(r'^\s*WEBRTC_COMMIT="([^"]*)"\s*$')
WEBRTC_COMMIT_VALUE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
COMMIT = re.compile(r"^[0-9a-f]{7,64}$")
VARIABLE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)\}")
GIT_DECLARATION = re.compile(
    r'^([A-Za-z0-9_-]+) = \{ git = "([^"]+)"(?:, rev = "([0-9a-f]+)")?$'
)
PATH_DECLARATION = re.compile(r'^([A-Za-z0-9_-]+) = \{ path = "([^"]+)"$')
OFFLINE_REPOSITORY = re.compile(
    r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?", re.IGNORECASE
)
DEPENDENCY_TABLES = ("dependencies", "dev-dependencies", "build-dependencies")


class CargoSnapshotError(RuntimeError):
    """Raised when the candidate cannot be compared reliably."""


@dataclass(frozen=True)
class GitCrate:
    repository: str
    commit: str
    unpack_path: str = ""
    references: frozenset[str] = frozenset()


@dataclass(frozen=True)
class OfflineSubstitution:
    crate: str
    url: str
    commit: str
    has_revision: bool
    declaration: str
    path: str
    line_index: int


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise CargoSnapshotError(f"Could not read {path} as UTF-8.") from error


def parse_webrtc_commit(ebuild_text: str) -> str:
    """Read the single explicit WebRTC prebuilt pin from the ebuild."""
    assignments = [
        line for line in ebuild_text.splitlines() if re.match(r"^\s*WEBRTC_COMMIT\s*=", line)
    ]
    if not assignments:
        raise CargoSnapshotError("Missing WEBRTC_COMMIT assignment.")
    if len(assignments) != 1:
        raise CargoSnapshotError("WEBRTC_COMMIT is defined more than once.")
    match = WEBRTC_COMMIT_ASSIGNMENT.fullmatch(assignments[0])
    if match is None or not WEBRTC_COMMIT_VALUE.fullmatch(match.group(1)):
        raise CargoSnapshotError("Malformed WEBRTC_COMMIT assignment.")
    return match.group(1)


def parse_upstream_webrtc_version(path: Path) -> str:
    """Read the WebRTC prebuilt version from the exact upstream source tree."""
    try:
        with path.open("rb") as corgi_file:
            corgi_toml = tomllib.load(corgi_file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise CargoSnapshotError(f"Could not parse {path}.") from error
    tools = corgi_toml.get("tools")
    if not isinstance(tools, dict):
        raise CargoSnapshotError("corgi.toml has no tools table.")
    webrtc_prebuilt = tools.get("webrtc-prebuilt")
    if not isinstance(webrtc_prebuilt, dict):
        raise CargoSnapshotError("corgi.toml has no tools.webrtc-prebuilt table.")
    version = webrtc_prebuilt.get("version")
    if not isinstance(version, str) or not version:
        raise CargoSnapshotError("corgi.toml has no non-empty tools.webrtc-prebuilt.version.")
    return version


def canonical_repository(value: str) -> str:
    """Normalize only harmless Git URL spelling differences."""
    parsed = urlsplit(value)
    if not parsed.scheme or not parsed.netloc or parsed.query or parsed.fragment:
        raise CargoSnapshotError(f"Malformed Git repository URL: {value!r}.")
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if not path:
        raise CargoSnapshotError(f"Malformed Git repository URL: {value!r}.")
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), path, "", ""))


def parse_git_crates(ebuild_text: str) -> dict[str, GitCrate]:
    """Read the simple associative-array form emitted by the ebuild."""
    lines = ebuild_text.splitlines()
    try:
        start = next(index for index, line in enumerate(lines) if GIT_CRATES_START.fullmatch(line))
    except StopIteration as error:
        raise CargoSnapshotError("Missing declare -A GIT_CRATES block.") from error

    crates: dict[str, GitCrate] = {}
    for line in lines[start + 1 :]:
        if line.strip() == ")":
            if not crates:
                raise CargoSnapshotError("GIT_CRATES block is empty.")
            return crates
        if not line.strip():
            continue
        match = GIT_CRATE_ENTRY.fullmatch(line)
        if match is None:
            raise CargoSnapshotError(f"Malformed GIT_CRATES entry: {line.strip()!r}.")
        name, value = match.groups()
        parts = value.split(";")
        if len(parts) != 3 or not all(parts):
            raise CargoSnapshotError(f"Malformed GIT_CRATES entry for {name!r}.")
        repository, commit, unpack_path = parts
        if not COMMIT.fullmatch(commit):
            raise CargoSnapshotError(f"Malformed GIT_CRATES commit for {name!r}: {commit!r}.")
        if name in crates:
            raise CargoSnapshotError(f"Duplicate GIT_CRATES entry for {name!r}.")
        crates[name] = GitCrate(canonical_repository(repository), commit, unpack_path=unpack_path)
    raise CargoSnapshotError("Unterminated GIT_CRATES block.")


def parse_lock(path: Path) -> dict[str, GitCrate]:
    try:
        with path.open("rb") as lock_file:
            lock = tomllib.load(lock_file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise CargoSnapshotError(f"Could not parse {path}.") from error

    packages = lock.get("package")
    if not isinstance(packages, list):
        raise CargoSnapshotError("Cargo.lock has no package list.")
    crates: dict[str, GitCrate] = {}
    for package in packages:
        if not isinstance(package, dict):
            raise CargoSnapshotError("Cargo.lock has a malformed package entry.")
        source = package.get("source")
        if source is None:
            continue
        name = package.get("name")
        if not isinstance(name, str) or not isinstance(source, str):
            raise CargoSnapshotError("Cargo.lock has a malformed package source.")
        if not source.startswith("git+"):
            continue
        repository_and_query, separator, commit = source[4:].partition("#")
        if not separator or not COMMIT.fullmatch(commit):
            raise CargoSnapshotError(f"Malformed Git source for {name!r}: {source!r}.")
        repository, _, reference = repository_and_query.partition("?")
        repository = canonical_repository(repository)
        existing = crates.get(name)
        if existing is not None and (existing.repository, existing.commit) != (repository, commit):
            raise CargoSnapshotError(f"Cargo.lock has conflicting Git sources for {name!r}.")
        references = existing.references if existing is not None else frozenset()
        crates[name] = GitCrate(repository, commit, references=references | {reference})
    return crates


def expand_variables(
    value: str, variables: dict[str, str], label: str, *, allow_external: bool = False
) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        try:
            return variables[name]
        except KeyError as error:
            if allow_external:
                return match.group(0)
            raise CargoSnapshotError(f"{label} references undefined variable {name!r}.") from error

    return VARIABLE.sub(replace, value).replace(r'\"', '"')


def parse_offline_substitutions(
    ebuild_text: str, git_crates: dict[str, GitCrate]
) -> list[OfflineSubstitution]:
    """Validate the existing explicit local Cargo replacement convention."""
    variables: dict[str, str] = {}
    declaration_lines: dict[str, int] = {}
    commit_sources: dict[str, GitCrate] = {}
    # Ebuild не выполняем: читаем только известную форму local assignments,
    # чтобы проверить pins без запуска команд из файла.
    lines = ebuild_text.splitlines()
    for index, line in enumerate(lines):
        match = LOCAL_ASSIGNMENT.fullmatch(line)
        if match is not None:
            name, value = match.groups()
            if name in variables:
                raise CargoSnapshotError(f"Duplicate local variable {name!r}.")
            variables[name] = value
            if name.endswith("_GIT"):
                declaration_lines[name] = index
        elif re.match(r"^\s*local\s+[A-Z][A-Z0-9_]*_GIT\s*=", line):
            raise CargoSnapshotError(f"Malformed offline Git declaration: {line.strip()!r}.")

    for line in lines:
        match = GIT_CRATE_COMMIT_ASSIGNMENT.fullmatch(line)
        if match is None:
            continue
        crate, name = match.groups()
        if name in variables:
            raise CargoSnapshotError(f"Duplicate offline commit assignment for {name!r}.")
        try:
            commit_sources[name] = git_crates[crate]
            variables[name] = commit_sources[name].commit
        except KeyError as error:
            raise CargoSnapshotError(
                f"Offline commit {name!r} references missing GIT_CRATES entry {crate!r}."
            ) from error

    substitutions: list[OfflineSubstitution] = []
    for name, index in declaration_lines.items():
        raw_declaration = variables[name]
        stem = name.removesuffix("_GIT")
        declaration = expand_variables(raw_declaration, variables, name)
        match = GIT_DECLARATION.fullmatch(declaration)
        if match is None:
            raise CargoSnapshotError(f"Malformed offline Git declaration {name!r}.")
        crate, url, declared_commit = match.groups()
        if not OFFLINE_REPOSITORY.fullmatch(url) or r'\"' + url + r'\"' not in raw_declaration:
            raise CargoSnapshotError(f"Unsupported offline Git URL for {name!r}.")
        commit_variables = VARIABLE.findall(raw_declaration)
        if not commit_variables:
            commit_variable = f"{stem}_COMMIT"
        elif len(commit_variables) == 1 and commit_variables[0].endswith("_COMMIT"):
            commit_variable = commit_variables[0]
        else:
            raise CargoSnapshotError(f"Offline Git declaration {name!r} has no single commit variable.")
        commit = variables.get(commit_variable)
        if commit is None or not COMMIT.fullmatch(commit):
            raise CargoSnapshotError(f"Malformed offline commit for {name!r}.")
        if declared_commit is not None and declared_commit != commit:
            raise CargoSnapshotError(f"Offline Git declaration {name!r} disagrees with its commit variable.")
        if crate not in git_crates:
            raise CargoSnapshotError(f"{crate}: offline substitution is missing from GIT_CRATES.")
        git_crate = git_crates[crate]
        commit_source = commit_sources.get(commit_variable, git_crate)
        if commit != git_crate.commit or commit_source.repository != git_crate.repository:
            raise CargoSnapshotError(f"{crate}: incompatible offline commit variable {commit_variable!r}.")

        path_variable = f"{stem}_PATH"
        try:
            path_declaration = expand_variables(
                variables[path_variable], variables, path_variable, allow_external=True
            )
        except KeyError as error:
            raise CargoSnapshotError(f"Missing offline path declaration {path_variable!r}.") from error
        path_match = PATH_DECLARATION.fullmatch(path_declaration)
        unpack_path = git_crate.unpack_path.replace("%commit%", commit)
        if path_match is None or path_match.groups() != (crate, "${WORKDIR}/" + unpack_path):
            raise CargoSnapshotError(f"{crate}: offline path {path_variable!r} differs from its GIT_CRATES unpack path.")
        substitutions.append(
            OfflineSubstitution(crate, url, commit, declared_commit is not None, declaration, path_match[2], index)
        )
    if len({item.crate for item in substitutions}) != len(substitutions):
        raise CargoSnapshotError("Duplicate curated offline Git substitution.")
    return substitutions


def offline_repositories(
    path: Path, substitutions: list[OfflineSubstitution], lock_crates: dict[str, GitCrate]
) -> dict[str, str]:
    """Resolve curated Git declarations and verify that their literal prefixes support substitution."""
    cargo_text = read_text(path)
    try:
        cargo_toml = tomllib.loads(cargo_text)
    except tomllib.TOMLDecodeError as error:
        raise CargoSnapshotError(f"Could not parse {path}.") from error

    targets = cargo_toml.get("target", {})
    patches = cargo_toml.get("patch", {})
    replacements = cargo_toml.get("replace", {})
    if any(not isinstance(table, dict) for table in (targets, patches, replacements)):
        raise CargoSnapshotError("Malformed target, patch or replace table in Cargo.toml.")
    scopes = [cargo_toml, cargo_toml.get("workspace", {}), *targets.values()]
    if any(not isinstance(scope, dict) for scope in scopes):
        raise CargoSnapshotError("Malformed workspace or target dependency scope in Cargo.toml.")
    tables = [scope[key] for scope in scopes for key in DEPENDENCY_TABLES if key in scope]
    tables.extend(patches.values())
    if any(not isinstance(table, dict) for table in tables):
        raise CargoSnapshotError("Malformed dependency table in Cargo.toml.")
    repositories: dict[str, str] = {}
    for substitution in substitutions:
        name = substitution.crate
        if name not in lock_crates:
            raise CargoSnapshotError(f"{name}: offline substitution is missing from Cargo.lock.")
        locked = lock_crates[name]
        if any(key.partition(":")[0] == name for key in replacements):
            raise CargoSnapshotError(f"{name}: unsupported upstream replace declaration.")
        declarations = []
        for table in tables:
            for key, declaration in table.items():
                # A registry dependency can refer to a Git override in a patch table.
                if not isinstance(declaration, dict) or "git" not in declaration:
                    continue
                if key == name or declaration.get("package") == name:
                    unsupported = {"branch", "tag", "path", "package", "registry", "registry-index", "workspace"}
                    if key != name or unsupported & declaration.keys():
                        raise CargoSnapshotError(f"{name}: unsupported upstream Git declaration.")
                    declarations.append(declaration)
        if not declarations:
            raise CargoSnapshotError(
                f"{name}: expected offline Git declaration is absent from upstream Cargo.toml."
            )
        url = declarations[0]["git"]
        if any(declaration != declarations[0] for declaration in declarations):
            raise CargoSnapshotError(f"{name}: conflicting upstream Git declarations.")
        if not isinstance(url, str) or not OFFLINE_REPOSITORY.fullmatch(url):
            raise CargoSnapshotError(f"{name}: unsupported upstream Git URL.")
        if canonical_repository(url) != locked.repository:
            raise CargoSnapshotError(f"{name}: upstream Git declaration repository differs from Cargo.lock.")
        revision = declarations[0].get("rev")
        if ("rev" in declarations[0]) != substitution.has_revision:
            raise CargoSnapshotError(f"{name}: unsupported upstream Git revision selector change.")
        if revision is not None and revision != locked.commit:
            raise CargoSnapshotError(f"{name}: upstream Git declaration revision differs from Cargo.lock.")
        if locked.references != {f"rev={revision}" if revision is not None else ""}:
            raise CargoSnapshotError(f"{name}: upstream Git declaration selector differs from Cargo.lock.")

        prefix = substitution.declaration.replace(f'"{substitution.url}"', f'"{url}"', 1)
        if prefix not in cargo_text:
            raise CargoSnapshotError(f"{name}: unsupported upstream Git declaration syntax.")
        path_prefix = f'{name} = {{ path = "{substitution.path}"'
        cargo_text = cargo_text.replace(prefix, path_prefix)
        # Compare the literal replacement with the intended changes to parsed TOML.
        # This catches lookalike text and declarations the ebuild would only partly replace.
        for declaration in declarations:
            del declaration["git"]
            declaration.pop("rev", None)
            declaration["path"] = substitution.path
        repositories[name] = url

    try:
        if tomllib.loads(cargo_text) == cargo_toml:
            return repositories
    except tomllib.TOMLDecodeError as error:
        raise CargoSnapshotError("Offline substitutions would produce invalid Cargo.toml.") from error
    raise CargoSnapshotError("Offline substitutions do not match the upstream Git declaration syntax.")


def compare_snapshots(upstream: dict[str, GitCrate], ebuild: dict[str, GitCrate]) -> list[str]:
    errors: list[str] = []
    # Сверяем по имени crate, чтобы отдельно показать добавление или удаление
    # зависимости, а также несовпадение URL репозитория или commit.
    for name in sorted(upstream.keys() - ebuild.keys()):
        errors.append(f"{name}: upstream Git dependency is missing from GIT_CRATES.")
    for name in sorted(ebuild.keys() - upstream.keys()):
        errors.append(f"{name}: GIT_CRATES entry is absent from upstream Cargo.lock.")
    for name in sorted(upstream.keys() & ebuild.keys()):
        upstream_crate = upstream[name]
        ebuild_crate = ebuild[name]
        if upstream_crate.repository != ebuild_crate.repository:
            errors.append(
                f"{name}: repository differs (upstream {upstream_crate.repository}, "
                f"ebuild {ebuild_crate.repository})."
            )
        if upstream_crate.commit != ebuild_crate.commit:
            errors.append(
                f"{name}: revision differs (upstream {upstream_crate.commit}, "
                f"ebuild {ebuild_crate.commit})."
            )
    return errors


def validate(ebuild_path: Path, source_path: Path) -> None:
    """Validate a candidate ebuild against one exact extracted upstream source tree."""
    ebuild_text = read_text(ebuild_path)
    webrtc_commit = parse_webrtc_commit(ebuild_text)
    upstream_webrtc_version = parse_upstream_webrtc_version(source_path / "corgi.toml")
    lock_crates = parse_lock(source_path / "Cargo.lock")
    ebuild_crates = parse_git_crates(ebuild_text)
    errors = compare_snapshots(lock_crates, ebuild_crates)
    if webrtc_commit != upstream_webrtc_version:
        errors.append(
            "WEBRTC_COMMIT differs from upstream corgi.toml\n"
            f"ebuild: {webrtc_commit}\n"
            f"upstream: {upstream_webrtc_version}"
        )
    if errors:
        raise CargoSnapshotError("\n".join(errors))

    substitutions = parse_offline_substitutions(ebuild_text, ebuild_crates)
    repositories = offline_repositories(source_path / "Cargo.toml", substitutions, lock_crates)
    for substitution in substitutions:
        if substitution.url != repositories[substitution.crate]:
            errors.append(
                f"{substitution.crate}: expected offline Git declaration is absent from upstream Cargo.toml."
            )
    if errors:
        raise CargoSnapshotError("\n".join(errors))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ebuild", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    try:
        validate(args.ebuild, args.source)
    except CargoSnapshotError as error:
        print(f"Cargo Git dependency snapshot: ERROR: {error}", file=sys.stderr)
        return 1
    print("Cargo Git dependency snapshot: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
