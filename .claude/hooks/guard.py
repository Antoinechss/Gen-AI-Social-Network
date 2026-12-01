#!/usr/bin/env python3
"""PreToolUse hook: blocks what the permission rules in settings.json can miss.

Claude Code's deny rules match a command's usual form: `git -C . push --force` or
`sh -c '...'` get past them. This also reads those. It blocks:
- reading .env files (.env.example is fine)
- force pushes
- deleting, moving or wiping files outside the repo and temporary folders
- deleting Docker volumes, which hold the databases, including other projects'

It asks the user when it can't tell where a command would act. It stops mistakes, not a
determined attacker: a program can still open any file itself. Standard library only;
tests in scripts/tests/test_guard.py.
"""

from __future__ import annotations  # for older versions of Python: a crash blocks nothing

import ast
import json
import os
import re
import shlex
import sys
from collections.abc import Iterator
from pathlib import Path

SHELLS = {"sh", "bash", "zsh", "dash"}
INTERPRETER = re.compile(r"^(?:sh|bash|zsh|dash|python[\d.]*|node|ruby|perl)$")
WRAPPERS = {"command", "builtin", "exec", "env", "nohup", "nice", "time", "xargs"}
DELETERS = {"rm", "rmdir", "unlink", "shred", "truncate", "mv"}
NEVER = {"mkfs", "dd", "diskutil"}
SEPARATOR = re.compile(r"^[;&|()\n]+$")
ASSIGNMENT = re.compile(r"^(\w+)=(.*)$", re.DOTALL)
VARIABLE = re.compile(r"\$(?:\{(\w+)[^}]*\}|(\w+))")
HEREDOC = re.compile(
    r"^(?P<start>[^\n]*?<<-?[ \t]*['\"]?(?P<tag>\w+)['\"]?[^\n]*\n)"
    r"(?P<body>.*?)(?P<end>^[ \t]*(?P=tag)[ \t]*$)",
    re.DOTALL | re.MULTILINE,
)
# The whole name of a file or folder, so not text that only mentions one.
ENV_NAME = re.compile(r"^\.env(?:$|[*?\[]|\.(?!example$)[\w.$*?\[\]{}-]*$)")
ENV_IN_TEXT = re.compile(
    r"(?:^|[\s'\"/=<(:@,])\.env(?![\w-])(?!\.example\b)", re.MULTILINE
)
PYTHON = re.compile(r"^python[\d.]*$")
RUNS_CODE = re.compile(
    r"^(?:subprocess|create_subprocess_\w+|system|popen|pty|exec[lv]?p?e?|eval"
    r"|(?:posix_)?spawn\w*|__import__|importlib|runpy)$"
)
"""In a script that uses one of these names, any text can be a command or code."""
OPENS_ENV = {"dotenv", "load_dotenv", "dotenv_values", "find_dotenv"}
ONLY_NAMES_FILES = {"ls", "test", "[", "echo", "printf", "gh"}
"""These don't show what's in a file they name."""


class Blocked(Exception):
    """Never allowed."""


class Unsure(Exception):
    """The user decides."""


def is_env_file(path: str) -> bool:
    return any(ENV_NAME.match(part) for part in path.split("/"))


def script_uses_env(source: str, *, python: bool) -> bool:
    """Whether a script can open a .env file. Python is parsed, so that one that only
    writes about them (in documentation, for example) is fine. Any other script, and
    Python that can't be parsed or that can run commands, can't mention one at all."""
    mentioned = bool(ENV_IN_TEXT.search(source))
    if not python:
        return mentioned
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return mentioned
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            value = node.value
            text = value if isinstance(value, str) else value.decode("latin-1")
            if is_env_file(text.strip()):
                return True
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.alias):
            names.update(node.name.split("."))
        elif isinstance(node, ast.ImportFrom):
            names.update((node.module or "").split("."))
    runs_code = any(RUNS_CODE.match(name) for name in names)
    return bool(names & OPENS_ENV) or (runs_code and mentioned)


class Guard:
    def __init__(self, project: str, cwd: str) -> None:
        self.project = Path(project).resolve()
        self.cwd: Path | None = Path(cwd)
        self.variables = {"PWD": cwd, "CLAUDE_PROJECT_DIR": project}
        for name in ("HOME", "TMPDIR"):
            if value := os.environ.get(name):
                self.variables[name] = value
        temporary = ["/tmp", "/var/folders", os.environ.get("TMPDIR") or "/tmp"]
        self.roots = [self.project, *(Path(path).resolve() for path in temporary)]

    # --- Commands ---

    def check(self, command: str) -> None:
        command = HEREDOC.sub(self._check_heredoc, command)
        # $(...) and `...` also run inside double quotes.
        for inner in re.findall(r"\$\(([^()]+)\)|`([^`]+)`", command):
            Guard.check(self._copy(), inner[0] or inner[1])
        for words in self._commands(command):
            self._check_words(words)

    def _copy(self) -> "Guard":
        copy = Guard(str(self.project), str(self.cwd or self.project))
        copy.variables, copy.cwd = dict(self.variables), self.cwd
        return copy

    def _check_heredoc(self, match: re.Match[str]) -> str:
        """Text such as a commit message is data, but not what a program runs."""
        # The whole line: the text can be piped to a program after it (`<<EOF | sh`).
        words = re.findall(r"[\w./-]+", match["start"])
        programs = {os.path.basename(word) for word in words}
        interpreters = {name for name in programs if INTERPRETER.match(name)}
        if interpreters:
            python = all(PYTHON.match(name) for name in interpreters)
            if script_uses_env(match["body"], python=python):
                raise Blocked("this script uses a .env file")
            if programs & SHELLS:
                self._copy().check(match["body"])
        return match["start"]

    def _commands(self, command: str) -> Iterator[list[str]]:
        lexer = shlex.shlex(
            command.replace("\\\n", " "), posix=True, punctuation_chars=";&|()<>\n"
        )
        lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
        words: list[str] = []
        try:
            for word in lexer:
                if SEPARATOR.match(word):
                    yield words
                    words = []
                else:
                    words.append(word)
        except ValueError:
            raise Unsure("the guard can't read this command's quotes") from None
        yield words

    def _check_words(self, words: list[str]) -> None:
        words = [w for w in words if w not in ("{", "}", "!", "then", "do", "else")]
        while words and (assignment := ASSIGNMENT.match(words[0])):
            name, value = assignment.groups()
            if is_env_file(value):
                raise Blocked("reading .env files isn't allowed")
            if (known := self._expand(value)) is None:
                self.variables.pop(name, None)
            else:
                self.variables[name] = known
            words = words[1:]
        while words and os.path.basename(words[0]) in (*WRAPPERS, "timeout"):
            skip = 2 if os.path.basename(words[0]) == "timeout" else 1
            words = words[skip:]
            while words and (words[0].startswith("-") or ASSIGNMENT.match(words[0])):
                words = words[1:]
        if not words:
            return
        name, args = os.path.basename(words[0]), words[1:]
        self._check_env(name, args)
        if name in SHELLS or name == "eval":
            self._check_inner(name, args)
        elif name == "sudo":
            raise Unsure("this command uses sudo")
        elif name in NEVER or name.startswith("mkfs."):
            raise Blocked(f"{name} can erase a whole disk")
        elif name == "cd":
            self._change_directory(args)
        elif name == "git":
            self._check_git(args)
        elif name == "docker":
            self._check_docker(args)
        elif name == "find":
            self._check_find(args)
        elif name in DELETERS:
            self._check_targets(name, [a for a in args if not a.startswith("-")])
        elif name in ("chmod", "chown") and any(
            re.match(r"^-\w*R|^--recursive$", a) for a in args
        ):
            paths = [a for a in args if not a.startswith("-")]
            self._check_targets(name, paths[1:])

    def _check_env(self, name: str, args: list[str]) -> None:
        if name in ONLY_NAMES_FILES or (name == "git" and "--no-index" not in args):
            return
        # Also after a runner, as in `uv run python -c ...`.
        programs = {os.path.basename(word) for word in (name, *args)}
        interpreters = {word for word in programs if INTERPRETER.match(word)}
        python = all(PYTHON.match(word) for word in interpreters)
        for arg in args:
            in_script = interpreters and script_uses_env(arg, python=python)
            # Paths can have spaces: this repo's own does.
            value = arg.split("=", 1)[-1].lstrip("@")
            if in_script or is_env_file(value):
                raise Blocked("reading .env files isn't allowed")

    def _check_inner(self, name: str, args: list[str]) -> None:
        if name == "eval":
            self._copy().check(" ".join(args))
            return
        for index, arg in enumerate(args[:-1]):
            if re.match(r"^-\w*c$", arg):
                self._copy().check(args[index + 1])
                return

    def _check_git(self, args: list[str]) -> None:
        directory = self.cwd
        while args and args[0].startswith("-"):
            if args[0] == "-C" and len(args) > 1:
                directory = self._resolve(args[1])
            args = args[2 if args[0] in ("-C", "-c") else 1 :]
        if not args:
            return
        action, options = args[0], args[1:]
        if action == "push" and any(
            re.match(r"^--force|^--mirror$|^-[a-zA-Z]*f|^\+", o) for o in options
        ):
            raise Blocked("force pushes aren't allowed")
        wipes = (action == "reset" and "--hard" in options) or (
            action == "clean" and any(re.match(r"^-\w*f|^--force$", o) for o in options)
        )
        if wipes and (directory is None or not self._inside(directory, itself=True)):
            raise Blocked(f"git {action} would erase work outside the repo")

    def _check_docker(self, args: list[str]) -> None:
        removes = (
            ("volume" in args and {"rm", "remove", "prune"} & set(args))
            or ("system" in args and "prune" in args)
            or ("down" in args and {"-v", "--volumes"} & set(args))
        )
        if removes:
            raise Blocked("this would delete Docker volumes, which hold the databases")

    def _check_find(self, args: list[str]) -> None:
        deletes = "-delete" in args or any(
            os.path.basename(after) in (*DELETERS, *SHELLS)
            for option, after in zip(args, args[1:])
            if option.startswith(("-exec", "-ok"))
        )
        if deletes:
            paths = []
            for arg in args:
                if arg.startswith(("-", "(", "!")):
                    break
                paths.append(arg)
            self._check_targets("find", paths or ["."], itself=True)

    # --- Paths ---

    def _expand(self, word: str) -> str | None:
        """The word with its variables replaced; None if one isn't known."""
        unknown = False

        def replace(match: re.Match[str]) -> str:
            nonlocal unknown
            value = self.variables.get(match[1] or match[2])
            unknown = unknown or not value
            return value or ""

        expanded = VARIABLE.sub(replace, word)
        if word.startswith("~"):
            expanded = os.path.expanduser(expanded)
        return None if unknown or "$" in expanded or "`" in expanded else expanded

    def _resolve(self, word: str) -> Path | None:
        expanded = self._expand(word)
        if expanded is None:
            return None
        # From the last folder before any wildcard.
        fixed = re.split(r"[*?\[{]", expanded, maxsplit=1)[0]
        if fixed != expanded:
            fixed = fixed.rpartition("/")[0] + "/" if "/" in fixed else "."
        path = Path(fixed)
        if not path.is_absolute():
            if self.cwd is None:
                return None
            path = self.cwd / path
        # rm removes a link, not what it points to.
        path = Path(os.path.normpath(path))
        if fixed != expanded:
            return path.resolve() / "*"
        return path.parent.resolve() / path.name if path.name else path

    def _change_directory(self, args: list[str]) -> None:
        paths = [arg for arg in args if not arg.startswith("-")]
        if args == ["-"]:
            self.cwd = None
        else:
            self.cwd = self._resolve(paths[0] if paths else "~")

    def _inside(self, path: Path, itself: bool) -> bool:
        path = path.resolve() if itself else path
        return any(root in path.parents or (itself and path == root) for root in self.roots)

    def _check_targets(self, name: str, words: list[str], itself: bool = False) -> None:
        for word in words:
            path = self._resolve(word)
            if path is None:
                raise Unsure(f"the guard can't tell where {name} would act ({word})")
            if not self._inside(path, itself):
                raise Blocked(f"{name} outside the repo isn't allowed ({path})")


def decide(event: dict[str, object]) -> tuple[str, str] | None:
    """The decision and its reason; None lets Claude Code's own rules decide."""
    tool_input = event.get("tool_input")
    values = tool_input if isinstance(tool_input, dict) else {}
    cwd = str(event.get("cwd") or os.getcwd())
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    try:
        if event.get("tool_name") == "Bash":
            Guard(project, cwd).check(str(values.get("command") or ""))
        else:
            for key in ("file_path", "notebook_path", "path", "glob"):
                if is_env_file(str(values.get(key) or "")):
                    raise Blocked("reading or changing .env files isn't allowed")
    except Blocked as exc:
        return "deny", f"{exc}. Don't work around this: ask the user."
    except Unsure as exc:
        return "ask", str(exc)
    return None


def main() -> None:
    try:
        decision = decide(json.load(sys.stdin))
    except Exception as exc:  # noqa: BLE001 - never let a bug here allow a command
        decision = "ask", f"the guard failed ({type(exc).__name__})"
    if decision:
        output = {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision[0],
            "permissionDecisionReason": decision[1],
        }
        print(json.dumps({"hookSpecificOutput": output}))


if __name__ == "__main__":
    main()
