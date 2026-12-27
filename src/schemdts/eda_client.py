"""Cross-platform wrapper for the JLCEDA Pro / EasyEDA Pro CLI."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union


class EdaClientError(RuntimeError):
    """Raised when an LCEDA/EasyEDA CLI invocation fails."""

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        returncode: Optional[int] = None,
        raw_output: str = "",
        payload: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.returncode = returncode
        self.raw_output = raw_output
        self.payload = payload


@dataclass(frozen=True)
class EdaSession:
    """Represents an active editor window session."""

    session_id: str
    status: str
    origin: str
    headless: bool
    mode: Optional[str] = None
    path: Optional[str] = None
    title: Optional[str] = None
    render_id: Optional[int] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EdaSession":
        return cls(
            session_id=str(data.get("sessionId", "")),
            status=str(data.get("status", "")),
            origin=str(data.get("origin", "")),
            headless=bool(data.get("headless", False)),
            mode=data.get("mode"),
            path=data.get("path"),
            title=data.get("title"),
            render_id=data.get("renderId"),
        )


@dataclass(frozen=True)
class EdaCommandResult:
    """Structured JSON envelope returned by the EDA CLI."""

    ok: bool
    value: Any = None
    error: Optional[Dict[str, Any]] = None
    logs: List[Any] = field(default_factory=list)
    duration_ms: Optional[int] = None
    raw_output: str = ""


def _candidate_paths() -> List[Path]:
    """Return platform-specific default installation paths."""
    system = platform.system()
    candidates: List[Path] = []
    if system == "Darwin":
        candidates.extend(
            [
                Path("/Applications/嘉立创EDA(专业版).app/Contents/MacOS/LCEDA-Pro"),
                Path("/Applications/LCEDA-Pro.app/Contents/MacOS/LCEDA-Pro"),
                Path("/Applications/EasyEDA Pro.app/Contents/MacOS/EasyEDA-Pro"),
                Path("/Applications/EasyEDA-Pro.app/Contents/MacOS/EasyEDA-Pro"),
            ]
        )
    elif system == "Windows":
        local_app = os.environ.get("LOCALAPPDATA", "")
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        for base in [local_app, program_files]:
            if not base:
                continue
            candidates.extend(
                [
                    Path(base) / "LCEDA-Pro" / "LCEDA-Pro.exe",
                    Path(base) / "JLCEDA-Pro" / "LCEDA-Pro.exe",
                    Path(base) / "EasyEDA-Pro" / "EasyEDA-Pro.exe",
                ]
            )
    else:
        candidates.extend(
            [
                Path("/opt/lceda-pro/lceda-pro"),
                Path("/opt/easyeda-pro/easyeda-pro"),
                Path("/usr/local/bin/lceda-pro"),
                Path("/usr/local/bin/easyeda-pro"),
            ]
        )
    return candidates


def detect_eda_binary(override: Optional[Union[str, Path]] = None) -> Path:
    """Locate the installed JLCEDA Pro / EasyEDA Pro executable."""
    if override is not None:
        path = Path(override).expanduser()
        if path.is_file():
            return path
        raise EdaClientError(f"Specified EDA CLI binary does not exist: {path}")

    for env_key in ("SCHEMDTS_EDA_BIN", "LCEDA_PRO_BIN", "EASYEDA_PRO_BIN"):
        env_val = os.environ.get(env_key)
        if env_val:
            path = Path(env_val).expanduser()
            if path.is_file():
                return path

    for name in ("lceda-pro", "easyeda-pro", "LCEDA-Pro", "EasyEDA-Pro"):
        found = shutil.which(name)
        if found:
            return Path(found)

    for candidate in _candidate_paths():
        if candidate.is_file():
            return candidate

    raise EdaClientError(
        "Could not locate JLCEDA Pro / EasyEDA Pro CLI binary. "
        "Install v4.1.70+ or set LCEDA_PRO_BIN=/path/to/LCEDA-Pro."
    )


def parse_json_envelope(stdout: str, stderr: str = "") -> Dict[str, Any]:
    """Extract the JSON envelope emitted by the EDA CLI."""
    text = stdout.strip()
    if text:
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        # Fallback: scan lines in reverse for a valid JSON object envelope.
        for line in reversed(text.splitlines()):
            candidate = line.strip()
            if not candidate.startswith("{"):
                continue
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict) and "ok" in parsed:
                    return parsed
            except json.JSONDecodeError:
                continue

    combined = "\n".join(part for part in (stdout.strip(), stderr.strip()) if part)
    raise EdaClientError(
        f"EDA CLI did not return a valid JSON envelope. Output: {combined[:400]}",
        raw_output=combined,
    )


class EdaClient:
    """High-level interface to drive JLCEDA Pro / EasyEDA Pro via CLI."""

    def __init__(
        self,
        binary_path: Optional[Union[str, Path]] = None,
        *,
        default_timeout_s: float = 60.0,
    ) -> None:
        self.binary_path = detect_eda_binary(binary_path)
        self.default_timeout_s = default_timeout_s

    def run_raw(
        self,
        args: Sequence[str],
        *,
        timeout_s: Optional[float] = None,
    ) -> subprocess.CompletedProcess:
        """Execute the CLI binary and return the CompletedProcess."""
        cmd = [str(self.binary_path), *args]
        try:
            return subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_s or self.default_timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise EdaClientError(
                f"EDA CLI command timed out after {timeout_s or self.default_timeout_s}s: {' '.join(args)}",
                code="TIMEOUT",
            ) from exc
        except OSError as exc:
            raise EdaClientError(
                f"Failed to execute EDA CLI binary {self.binary_path}: {exc}",
                code="SPAWN_ERROR",
            ) from exc

    def run_json(
        self,
        args: Sequence[str],
        *,
        timeout_s: Optional[float] = None,
        check_ok: bool = True,
    ) -> EdaCommandResult:
        """Run a CLI subcommand expecting the standard JSON envelope."""
        proc = self.run_raw(args, timeout_s=timeout_s)
        envelope = parse_json_envelope(proc.stdout, proc.stderr)
        result = EdaCommandResult(
            ok=bool(envelope.get("ok", False)),
            value=envelope.get("value"),
            error=envelope.get("error"),
            logs=list(envelope.get("logs") or []),
            duration_ms=envelope.get("durationMs"),
            raw_output=proc.stdout,
        )
        if check_ok and not result.ok:
            err = result.error or {}
            err_code = err.get("code") if isinstance(err, dict) else None
            err_msg = err.get("message") if isinstance(err, dict) else str(err)
            raise EdaClientError(
                f"EDA CLI error ({err_code or 'UNKNOWN'}): {err_msg}",
                code=err_code,
                returncode=proc.returncode,
                raw_output=proc.stdout or proc.stderr,
                payload=envelope,
            )
        return result

    def version_banner(self) -> str:
        """Return the first line of `--help`, which contains the exact product version."""
        proc = self.run_raw(["--help"])
        if proc.returncode != 0:
            raise EdaClientError(
                f"Failed to read --help (exit {proc.returncode}): {proc.stderr or proc.stdout}",
                returncode=proc.returncode,
                raw_output=proc.stdout or proc.stderr,
            )
        for line in proc.stdout.splitlines():
            if line.strip():
                return line.strip()
        return ""

    def doctor(self) -> Dict[str, Any]:
        """Probe the local bridge service and report connectivity and version status."""
        res = self.run_json(["doctor"])
        return dict(res.value or {})

    def list_sessions(self) -> List[EdaSession]:
        """List all active editor sessions (both user GUI and CLI-opened)."""
        res = self.run_json(["session", "list"])
        items = res.value or []
        return [EdaSession.from_dict(item) for item in items]

    def open_project(
        self,
        project_path: Optional[Union[str, Path]] = None,
        *,
        headless: bool = True,
        mode: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Open a project (or bare editor when project_path is None) and return session info."""
        args: List[str] = ["open"]
        if project_path is not None:
            normalized = Path(project_path).expanduser().resolve().as_posix()
            args.extend(["--path", normalized])
        args.append("--headless" if headless else "--no-headless")
        if mode:
            args.extend(["--mode", mode])
        res = self.run_json(args)
        return dict(res.value or {})

    def close_session(self, session_id: str, *, destroy: bool = False) -> Any:
        """Gracefully close a session."""
        args = ["session", "close", "--session", str(session_id)]
        if destroy:
            args.append("--destroy")
        return self.run_json(args).value

    def abort_session(self, session_id: str) -> Any:
        """Force-kill a session (last resort)."""
        return self.run_json(["session", "abort", "--session", str(session_id)]).value

    def invoke(
        self,
        session_id: str,
        code: str,
        *,
        args: Optional[Dict[str, Any]] = None,
        ext_uuid: Optional[str] = None,
        timeout_ms: int = 60000,
    ) -> EdaCommandResult:
        """Execute async JavaScript inside an editor session.

        Large snippets automatically use a temporary `--code-file` to avoid
        OS command-line length limits.
        """
        cli_args: List[str] = [
            "invoke",
            "--session",
            str(session_id),
            "--timeout",
            str(timeout_ms),
        ]
        if ext_uuid:
            cli_args.extend(["--ext-uuid", ext_uuid])
        if args is not None:
            cli_args.extend(["--args", json.dumps(args, ensure_ascii=False)])

        temp_file: Optional[Path] = None
        try:
            if len(code) > 1500 or "\n" in code:
                fd, tmp_path = tempfile.mkstemp(prefix="schemdts_invoke_", suffix=".js")
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(code)
                temp_file = Path(tmp_path)
                cli_args.extend(["--code-file", temp_file.as_posix()])
            else:
                cli_args.extend(["--code", code])

            return self.run_json(cli_args, timeout_s=max(self.default_timeout_s, timeout_ms / 1000.0 + 10.0))
        finally:
            if temp_file and temp_file.exists():
                try:
                    temp_file.unlink()
                except OSError:
                    pass

    def validate_file(
        self,
        file_path: Union[str, Path],
        *,
        lenient: bool = False,
        no_schema: bool = False,
        max_problems: Optional[int] = None,
    ) -> EdaCommandResult:
        """Validate a complete eprj3 source text file (e.g. .esch2 / .epcb2)."""
        normalized = Path(file_path).expanduser().resolve().as_posix()
        args = ["format", "validate", "--file", normalized]
        if lenient:
            args.append("--lenient")
        if no_schema:
            args.append("--no-schema")
        if max_problems is not None:
            args.extend(["--max-problems", str(max_problems)])
        # Return envelope even when ok=False so callers can inspect validation problems.
        return self.run_json(args, check_ok=False)

    def doc_api(
        self,
        *,
        class_name: Optional[str] = None,
        method_name: Optional[str] = None,
        search: Optional[str] = None,
    ) -> Any:
        """Query the built-in static editor API reference."""
        args = ["doc", "api"]
        if class_name:
            args.extend(["--class-name", class_name])
        if method_name:
            args.extend(["--method-name", method_name])
        if search:
            args.extend(["--search", search])
        return self.run_json(args).value

    def doc_format(
        self,
        *,
        type_name: Optional[str] = None,
        search: Optional[str] = None,
    ) -> Any:
        """Query the built-in eprj3 format reference."""
        args = ["doc", "format"]
        if type_name:
            args.extend(["--type-name", type_name])
        if search:
            args.extend(["--search", search])
        return self.run_json(args).value
