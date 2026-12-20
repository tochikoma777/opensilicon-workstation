"""Container sandbox policy and tool-boundary enforcement."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from adapters.base import AdapterError


class SandboxViolation(AdapterError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


DEFAULT_SECCOMP = (
    Path(__file__).resolve().parents[1] / "deploy" / "sandbox" / "seccomp.json"
)
SECRET_KEY = re.compile(r"(SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|(^|_)KEY($|_))", re.IGNORECASE)
SHELL_META = re.compile(r"[;|`\n\x00]|\$\(")
HIGH_RISK_ACTIONS = frozenset(
    {"delete", "network", "host_write", "docker_socket", "gpu"}
)


def _non_root_user() -> str:
    uid = os.getuid()
    gid = os.getgid()
    if uid == 0:
        uid = 65532
    if gid == 0:
        gid = 65532
    return f"{uid}:{gid}"


def validate_seccomp_profile(path: Path) -> None:
    if not path.is_file():
        raise SandboxViolation("SECCOMP_MISSING", f"seccomp profile not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SandboxViolation("SECCOMP_INVALID", f"invalid seccomp profile: {exc}") from exc
    if not isinstance(data, Mapping) or data.get("defaultAction") != "SCMP_ACT_ERRNO":
        raise SandboxViolation(
            "SECCOMP_NOT_DENY_BY_DEFAULT",
            "seccomp profile must use SCMP_ACT_ERRNO as defaultAction",
        )
    if not data.get("syscalls"):
        raise SandboxViolation("SECCOMP_INVALID", "seccomp profile requires syscall rules")


def validate_environment(
    env: Mapping[str, str], allowlist: Sequence[str] = ("HOME", "LANG", "LC_ALL")
) -> dict[str, str]:
    allowed = set(allowlist)
    cleaned: dict[str, str] = {}
    for key, value in env.items():
        if key not in allowed:
            raise SandboxViolation(
                "ENV_NOT_ALLOWED", f"environment variable is not allowlisted: {key}"
            )
        if SECRET_KEY.search(key) or any(
            marker in str(value).lower()
            for marker in ("api_key=", "authorization: bearer", "token=")
        ):
            raise SandboxViolation("SECRET_IN_ENV", f"secret-like environment rejected: {key}")
        if not isinstance(value, str):
            raise SandboxViolation("INVALID_ENV", f"environment value must be string: {key}")
        cleaned[key] = value
    return cleaned


def validate_tool_path(path: str | Path, allowed_roots: Sequence[str | Path]) -> Path:
    candidate = Path(path)
    if any(part == ".." for part in candidate.parts):
        raise SandboxViolation("PATH_TRAVERSAL", f"path traversal rejected: {path}")
    resolved = candidate.resolve(strict=False)
    roots = [Path(root).resolve(strict=False) for root in allowed_roots]
    if not any(resolved.is_relative_to(root) for root in roots):
        raise SandboxViolation(
            "PATH_OUTSIDE_ALLOWLIST", f"path is outside allowlisted roots: {path}"
        )
    return resolved


def validate_tool_command(
    argv: Sequence[str], allowed_commands: Sequence[str]
) -> tuple[str, ...]:
    if not argv or not isinstance(argv[0], str) or not argv[0]:
        raise SandboxViolation("EMPTY_COMMAND", "tool command must have an executable")
    executable = Path(argv[0]).name
    if executable not in set(allowed_commands):
        raise SandboxViolation(
            "COMMAND_NOT_ALLOWED", f"command is not allowlisted: {executable}"
        )
    for argument in argv:
        if not isinstance(argument, str):
            raise SandboxViolation("INVALID_ARGUMENT", "command arguments must be strings")
        if SHELL_META.search(argument):
            raise SandboxViolation(
                "SHELL_METACHARACTER", f"shell metacharacter rejected in argument: {argument}"
            )
    return tuple(argv)


def require_hitl(action: str, *, approved: bool = False) -> None:
    if action in HIGH_RISK_ACTIONS and not approved:
        raise SandboxViolation(
            "HITL_REQUIRED", f"human approval is required for high-risk action: {action}"
        )


@dataclass(frozen=True)
class SandboxPolicy:
    runtime: str
    image_ref: str
    workspace: Path
    pdk_root: Path
    workdir: str = "/work"
    pdk_mount: str = "/pdk"
    seccomp_profile: Path = DEFAULT_SECCOMP
    apparmor_profile: str = "docker-default"
    network: str = "none"
    readonly_rootfs: bool = True
    cap_drop: tuple[str, ...] = ("ALL",)
    no_new_privileges: bool = True
    user: str = field(default_factory=_non_root_user)
    cpus: float = 4
    memory: str = "8g"
    pids_limit: int = 256
    nofile_limit: int = 1024
    tmpfs_size: str = "1g"
    env_allowlist: tuple[str, ...] = ("HOME", "LANG", "LC_ALL")
    env: Mapping[str, str] = field(default_factory=lambda: {"HOME": "/tmp"})

    @classmethod
    def from_adapter_config(
        cls,
        config: Any,
        *,
        workspace: Path,
        pdk_root: Path,
        user: str | None = None,
    ) -> "SandboxPolicy":
        if config.image_digest is None:
            raise SandboxViolation("IMAGE_UNLOCKED", "image_digest must be locked")
        container = config.container
        sandbox = getattr(config, "sandbox", {}) or {}
        repo_root = Path(__file__).resolve().parents[1]
        profile_value = sandbox.get("seccomp_profile", str(DEFAULT_SECCOMP))
        profile_path = Path(profile_value)
        if not profile_path.is_absolute():
            profile_path = repo_root / profile_path
        cpus = config.resources.get("cpu", 4)
        memory_gb = config.resources.get("mem_gb", 8)
        memory = f"{memory_gb}g" if isinstance(memory_gb, (int, float)) else str(memory_gb)
        return cls(
            runtime=container["runtime"],
            image_ref=f"{container['image']}@{config.image_digest}",
            workspace=workspace,
            pdk_root=pdk_root,
            workdir=container["workdir"],
            pdk_mount=container["pdk_root"],
            seccomp_profile=profile_path.resolve(),
            apparmor_profile=sandbox.get("apparmor_profile", "docker-default"),
            user=user or _non_root_user(),
            cpus=float(cpus),
            memory=memory,
            pids_limit=int(sandbox.get("pids_limit", 256)),
            nofile_limit=int(sandbox.get("nofile_limit", 1024)),
            tmpfs_size=str(sandbox.get("tmpfs_size", "1g")),
            env_allowlist=tuple(
                sandbox.get("env_allowlist", ("HOME", "LANG", "LC_ALL"))
            ),
        )


def build_sandbox_command(
    policy: SandboxPolicy, run_args: Sequence[str]
) -> tuple[str, ...]:
    if policy.runtime not in ("docker", "podman"):
        raise SandboxViolation("INVALID_RUNTIME", f"unsupported runtime: {policy.runtime}")
    if policy.network != "none":
        raise SandboxViolation("NETWORK_NOT_DENIED", "network must default to none")
    if not policy.readonly_rootfs:
        raise SandboxViolation("ROOTFS_WRITABLE", "container root filesystem must be read-only")
    if tuple(policy.cap_drop) != ("ALL",):
        raise SandboxViolation("CAPABILITIES_NOT_DROPPED", "cap_drop must be ALL")
    if not policy.no_new_privileges:
        raise SandboxViolation("PRIVILEGE_ESCALATION", "no-new-privileges is required")
    uid = policy.user.split(":", 1)[0]
    if uid in ("0", "root"):
        raise SandboxViolation("RUNNING_AS_ROOT", "container must run as non-root")
    if policy.cpus <= 0 or not policy.memory or policy.pids_limit <= 0:
        raise SandboxViolation("INVALID_RESOURCE_LIMIT", "resource limits must be positive")
    validate_seccomp_profile(policy.seccomp_profile)
    env = validate_environment(policy.env, policy.env_allowlist)
    workspace = policy.workspace.resolve()
    pdk_root = policy.pdk_root.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    pdk_root.mkdir(parents=True, exist_ok=True)
    command = [
        policy.runtime,
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        f"--security-opt=apparmor={policy.apparmor_profile}",
        f"--security-opt=seccomp={policy.seccomp_profile}",
        "--user",
        policy.user,
        f"--pids-limit={policy.pids_limit}",
        f"--memory={policy.memory}",
        f"--cpus={policy.cpus}",
        f"--ulimit=nofile={policy.nofile_limit}:{policy.nofile_limit}",
    ]
    for key, value in sorted(env.items()):
        command.extend(["--env", f"{key}={value}"])
    command.extend(
        [
            "--workdir",
            policy.workdir,
            "--tmpfs",
            f"/tmp:rw,noexec,nosuid,size={policy.tmpfs_size}",
            "--mount",
            f"type=bind,source={workspace},target={policy.workdir}",
            "--mount",
            f"type=bind,source={pdk_root},target={policy.pdk_mount},readonly",
            policy.image_ref,
            *run_args,
        ]
    )
    return tuple(command)
