#!/usr/bin/env python3
"""Migrate starter-owned Claude settings without overwriting owner customizations."""

from pathlib import Path
import json
import os
import re
import sys
import tempfile


# {H} is the agent home, derived from the settings path at migrate() time: on
# multi-instance boxes each bot lives under its own /home/<user>.
# These are the old kit registrations, including their event and matcher.
# A user's command may mention one of the same helpers for a different job.
DEPRECATED_HOOKS = (
    ("PreToolUse", "Bash|Agent|SendMessage", "{H}/bin/tg-native-task"),
    # Owner, 04.11.2026: the note also meets a background loop in Bash; the Monitor-only entry gives way to Monitor|Bash.
    ("PostToolUse", "Monitor", "{H}/bin/monitor-wakeup-note"),
    ("SessionStart", None, "{H}/bin/answer-context scheduled-hook"),
    ("SessionStart", None, "{H}/bin/vault-index"),
    ("UserPromptSubmit", None, "{H}/bin/cash-thread-capture"),
    ("PostToolUse", "mcp__plugin_telegram_telegram__(reply|edit_message)",
     "{H}/bin/tg-thread-snapshot"),
    ("PostToolUse", "Write|Edit|MultiEdit",
     "jq -r '.tool_input.file_path // .tool_response.filePath // \"\"' "
     "| grep -q \"^{H}/obsidian-vault/\" && {H}/bin/vault-sync &"),
    ("SessionStart", None, "/opt/claude-graphify/bin/graphify hook-guard read"),
)
MANAGED_HOOKS = (
    ("PreCompact", None, "{H}/bin/tg-compaction-notice", 10),
    ("SessionStart", None, "{H}/bin/wiki-hot-inject", 10),
    # Owner, 15.11.2026: a helper gets the owner's profile with his corrections too.
    ("SubagentStart", None, "{H}/bin/wiki-hot-inject --subagent", 10),
    ("SessionStart", "compact", "{H}/bin/tg-context-inject", 5),
    # Missing until 19.11.2026: the hook noted what a session's instructions hold at its start, and nothing ran it then.
    ("SessionStart", "startup|resume", "{H}/bin/tg-context-inject --instructions-read", 5),
    ("UserPromptSubmit", None, "{H}/bin/tg-context-inject", 5),
    # Owner, 05.12.2026 («Откуда опять 3500 знаков?»): the owner's section whole however long, in parts the CLI passes
    # whole (owner-rules-part PARTS), with every message, after a compaction and at every helper's start. 10 s: a task's
    # return waits for tg-context-inject's decision, which may take its whole 5 s, and is rendered after it.
    *((event, matcher, f"{{H}}/bin/owner-rules-part {number}", 10)
      for event, matcher in (("UserPromptSubmit", None), ("SessionStart", "compact"), ("SubagentStart", None))
      for number in range(1, 5)),
    # Owner, 08.12.2026 («почему он не прочитал файл»): the messages of a chat that do not fit its block come into the
    # context whole instead of a file the session is told to read, in parts the CLI passes whole (history-part PARTS),
    # where tg-context-inject runs a chat: every turn, and a compaction. 10 s: a part waits for that hook's set, which
    # may take its whole 5 s.
    *((event, matcher, f"{{H}}/bin/history-part {number}", 10)
      for event, matcher in (("SessionStart", "compact"), ("UserPromptSubmit", None)) for number in range(1, 9)),
    # In the template since 18.08.2026 and missing here until 10.11.2026: an agent installed earlier had the file and
    # no registration, so its subagent results were never checked.
    ("UserPromptSubmit", None, "{H}/bin/subagent-result-nudge", 5),
    ("UserPromptSubmit", None, "{H}/bin/tg-confirm-press", 5),
    ("PreToolUse", "Bash", "{H}/bin/no-nested-claude-guard", 5),
    ("PreToolUse", "mcp__plugin_telegram_telegram__reply", "{H}/bin/tg-format-enforcer", 5),
    # Product owner, 13.11.2026: a reply that claims what the turn did not do goes back once (tg-answer-check).
    ("PreToolUse", "mcp__plugin_telegram_telegram__reply|mcp__plugin_telegram_telegram__edit_message",
     "{H}/bin/tg-answer-check", 10),
    ("PreToolUse", "Bash|Read|Edit|Write|MultiEdit", "{H}/bin/no-secrets-guard", 5),
    ("PreToolUse", "Bash|Edit|Write|MultiEdit", "{H}/bin/memory-budget-guard", 5),
    ("PreToolUse", "Bash|Edit|Write|MultiEdit", "{H}/bin/settings-model-guard", 90),
    ("PreToolUse", "Bash|Agent|SendMessage|Read|Glob|Grep|WebSearch|WebFetch|Edit|Write|MultiEdit|NotebookEdit|mcp__playwright__.*",
     "{H}/bin/tg-native-task", 10),
    ("PostToolUse", "Bash|Agent|SendMessage|TaskStop", "{H}/bin/tg-native-task", 10),
    ("PostToolUse", "Monitor|Bash", "{H}/bin/monitor-wakeup-note", 5),
    ("PostToolUseFailure", "Bash|Agent|SendMessage|TaskStop", "{H}/bin/tg-native-task", 10),
    ("PostToolBatch", None, "{H}/bin/tg-native-task", 10),
    ("Stop", None, "{H}/bin/tg-reply-stop-guard", 35),
    # Resolving task results precedes the final ledger write. Under CPU pressure
    # a 5 s cutoff left a delivered callback open and held later messages.
    ("Stop", None, "{H}/bin/tg-turn-end", 20),
    ("StopFailure", None, "{H}/bin/tg-turn-end", 20),
    ("SessionStart", None, "{H}/bin/tg-turn-end", 5),
)

PROTECTED_DENY_RULES = (
    "Read({H}/.claude/channels/telegram/.env)",
    "Read({H}/.claude/.credentials.json)",
    "Read(/etc/claude-tg-starter/**)",
    "Edit({H}/.claude/channels/telegram/.env)",
    "Edit({H}/.claude/.credentials.json)",
    "Edit(/etc/claude-tg-starter/**)",
    # Owner, 20.11.2026: «агент всегда должен ставить кроны не в сессии, а те, которые переживают перезагрузку
    # сервера». These timers live in one CLI process (or run in Anthropic's cloud, away from this server): a reminder
    # set with them dies with the session. The agent's one scheduler is ~/bin/reminder-task.
    "CronCreate",
    "CronDelete",
    "CronList",
    "ScheduleWakeup",
    "RemoteTrigger",
    # Yield holds the turn open while background work runs, and the receiver hands over the next message only when the
    # turn is over: one agent, 30.12.2026, heard no chat for 13 minutes. The finished work wakes the session anyway.
    "Yield",
)
DEPRECATED_DENY_RULES = (
    "Write({H}/.claude/channels/telegram/.env)",
    "Write({H}/.claude/.credentials.json)",
    "Write(/etc/claude-tg-starter/**)",
)
DEPRECATED_MARKETPLACES = ("lazyweb",)
DEPRECATED_PLUGINS = ("lazyweb@lazyweb",)
# Owner, 23.10.2026: «зачем физически обрезать?» The kit's own listing cut is retired: descriptions at 240 (03.09) and 18
# video skills by name only (25.08). Skills are written short at the source (skill-doctor holds the kit's at 200) and
# the listing carries every description whole. An install still on these old kit values gets the template's.
RETIRED_LISTING_VALUES = {"skillListingBudgetFraction": 0.08, "skillListingMaxDescChars": 240}
RETIRED_NAME_ONLY = frozenset((
    "embedded-captions", "faceless-explainer", "figma", "general-video", "hyperframes-animation", "hyperframes-cli",
    "hyperframes-core", "hyperframes-creative", "hyperframes-keyframes", "hyperframes-registry", "media-use",
    "motion-graphics", "music-to-video", "pr-to-video", "product-launch-video", "remotion-to-hyperframes", "slideshow",
    "talking-head-recut",
))
SKILL_OVERRIDE_STATES = frozenset(
    ("on", "name-only", "user-invocable-only", "off")
)


def load_managed_plugin_policy(path: Path) -> tuple[set[str], set[str], set[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("managed plugin policy must be an object")
    enabled = data.get("enabled")
    managed = data.get("managed")
    # Absent in policies written before the distinction existed, where every
    # shipped plugin was treated as mandatory.
    required = data.get("required", enabled)
    for name, values in (
        ("enabled", enabled),
        ("managed", managed),
        ("required", required),
    ):
        if (
            not isinstance(values, list)
            or any(not isinstance(value, str) or not value for value in values)
        ):
            raise ValueError(
                f"managed plugin policy {name} must be a list of strings"
            )
    if not set(enabled).issubset(set(managed)):
        raise ValueError("enabled plugins must be a subset of managed plugins")
    if not set(required).issubset(set(enabled)):
        raise ValueError("required plugins must be a subset of enabled plugins")
    return set(enabled), set(managed), set(required)


def hook_command(hook: object) -> str:
    if not isinstance(hook, dict):
        return ""
    return str(hook.get("command", ""))


def skill_overrides(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or any(
        not isinstance(name, str)
        or not name
        or not isinstance(state, str)
        or state not in SKILL_OVERRIDE_STATES
        for name, state in (value.items() if isinstance(value, dict) else ())
    ):
        raise ValueError(
            "skillOverrides must map skill names to valid visibility states"
        )
    return value


def migrate(
    path: Path,
    managed_template: Path | None = None,
    managed_plugins_path: Path | None = None,
) -> None:
    original = path.stat()
    # <home>/.claude/settings.json → <home>
    home = str(path.resolve().parent.parent)
    # Deprecated entries are matched against BOTH the derived home and the
    # historical /home/claude literal, so legacy hooks are still cleaned up on
    # settings files that moved to another instance home.
    deprecated_hooks = {
        (event, matcher, command.format(H=agent_home))
        for agent_home in (home, "/home/claude")
        for event, matcher, command in DEPRECATED_HOOKS
    }
    managed_hooks = tuple(
        (event, matcher, command.format(H=home), timeout)
        for event, matcher, command, timeout in MANAGED_HOOKS
    )
    protected_deny_rules = tuple(v.format(H=home) for v in PROTECTED_DENY_RULES)
    deprecated_deny_rules = tuple(dict.fromkeys(
        [v.format(H=home) for v in DEPRECATED_DENY_RULES]
        + [v.format(H="/home/claude") for v in DEPRECATED_DENY_RULES]
    ))
    data = json.loads(path.read_text(encoding="utf-8"))

    # Lazyweb is a standalone skill pack, not a Claude plugin marketplace. Older
    # templates registered its Git repository as a marketplace, which made every
    # plugin install report a fatal error because marketplace.json does not exist.
    marketplaces = data.get("extraKnownMarketplaces", {})
    if isinstance(marketplaces, dict):
        for name in DEPRECATED_MARKETPLACES:
            marketplaces.pop(name, None)
    enabled_plugins = data.get("enabledPlugins", {})
    if isinstance(enabled_plugins, dict):
        for plugin in DEPRECATED_PLUGINS:
            enabled_plugins.pop(plugin, None)

    hooks = data.setdefault("hooks", {})

    for event, entries in list(hooks.items()):
        if not isinstance(entries, list):
            continue
        kept_entries = []
        for entry in entries:
            if not isinstance(entry, dict):
                kept_entries.append(entry)
                continue
            actions = entry.get("hooks")
            if not isinstance(actions, list):
                kept_entries.append(entry)
                continue
            kept_actions = [
                action for action in actions
                if not (
                    isinstance(action, dict)
                    and action.get("type") == "command"
                    and (event, entry.get("matcher"), hook_command(action))
                    in deprecated_hooks
                )
            ]
            if kept_actions:
                entry["hooks"] = kept_actions
                kept_entries.append(entry)
        hooks[event] = kept_entries

    for event, matcher, command, timeout in managed_hooks:
        entries = hooks.setdefault(event, [])
        already_present = any(
            command == hook_command(action)
            for entry in entries
            if isinstance(entry, dict)
            for action in entry.get("hooks", [])
            if isinstance(entry.get("hooks"), list)
        )
        # A registration whose time the kit raised keeps none of an older kit's 5 s (the parts had 5 s until 05.12.2026).
        if already_present and (event in ("Stop", "StopFailure") or "/bin/owner-rules-part " in command):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                for action in entry.get("hooks", []):
                    if (
                        isinstance(action, dict)
                        and command == hook_command(action)
                        and action.get("timeout") == 5
                    ):
                        action["timeout"] = timeout
        elif not already_present:
            entry = {
                "hooks": [
                    {
                        "type": "command",
                        "command": command,
                        "timeout": timeout,
                    }
                ]
            }
            if matcher:
                entry["matcher"] = matcher
            entries.append(entry)

    template = None
    if managed_template is not None:
        # The kit template carries {{AGENT_HOME}} placeholders; substitute the
        # actual home before merging managed rules into live settings.
        template = json.loads(
            managed_template.read_text(encoding="utf-8").replace("{{AGENT_HOME}}", home)
        )

        marketplaces = data.setdefault("extraKnownMarketplaces", {})
        managed_marketplaces = template.get("extraKnownMarketplaces", {})
        if isinstance(marketplaces, dict) and isinstance(managed_marketplaces, dict):
            # Kit-owned marketplace definitions are refreshed, while owner-added
            # marketplaces remain untouched.
            marketplaces.update(managed_marketplaces)

        enabled_plugins = data.setdefault("enabledPlugins", {})
        managed_plugins = template.get("enabledPlugins", {})
        if isinstance(enabled_plugins, dict) and isinstance(managed_plugins, dict):
            if managed_plugins_path is None:
                # Legacy source-tree updates preserve an owner's explicit false.
                for plugin, enabled in managed_plugins.items():
                    enabled_plugins.setdefault(plugin, enabled)
            else:
                selected, managed, required = load_managed_plugin_policy(
                    managed_plugins_path
                )
                if selected != set(managed_plugins):
                    raise ValueError(
                        "managed plugin policy does not match settings template"
                    )
                for plugin in managed - selected:
                    enabled_plugins.pop(plugin, None)
                for plugin in selected:
                    if plugin in required:
                        enabled_plugins[plugin] = managed_plugins[plugin]
                    else:
                        # An owner who switched a plugin off meant it. Rewriting
                        # that on every update made the choice unavailable: it
                        # came back each time, and the check then refused to
                        # update at all while it was off.
                        enabled_plugins.setdefault(plugin, managed_plugins[plugin])

                active_marketplaces = {
                    plugin.rsplit("@", maxsplit=1)[1]
                    for plugin in enabled_plugins
                    if "@" in plugin
                }
                managed_marketplaces = {
                    plugin.rsplit("@", maxsplit=1)[1]
                    for plugin in managed
                    if "@" in plugin
                }
                for marketplace in managed_marketplaces - active_marketplaces:
                    marketplaces.pop(marketplace, None)

        if "model" not in data and "model" in template:
            data["model"] = template["model"]
        for key, old in RETIRED_LISTING_VALUES.items():
            if key in template and data.get(key) == old:
                data[key] = template[key]
        if "skillListingBudgetFraction" in template:
            # The kit default keeps the complete active skill catalog visible.
            # Preserve an owner's explicit budget choice.
            data.setdefault(
                "skillListingBudgetFraction",
                template["skillListingBudgetFraction"],
            )
        if "skillListingMaxDescChars" in template:
            # One description in the listing stays short: vendored skills
            # bring paragraphs, and the listing is paid for on every turn.
            data.setdefault(
                "skillListingMaxDescChars",
                template["skillListingMaxDescChars"],
            )
        if "bashOutputMaxChars" in template:
            # Newer CLIs size inline command output only from this key (the env above then sizes the saved read-back).
            data.setdefault("bashOutputMaxChars", template["bashOutputMaxChars"])
        if "skillOverrides" in template:
            managed_skill_overrides = skill_overrides(template["skillOverrides"])
            live_skill_overrides = data.get("skillOverrides")
            if live_skill_overrides is None:
                live_skill_overrides = {}
                data["skillOverrides"] = live_skill_overrides
            live_skill_overrides = skill_overrides(live_skill_overrides)
            for name, state in managed_skill_overrides.items():
                # The retired name-only default takes the kit's current state (owner, 29.10.2026: off for the video duplicates).
                if name in RETIRED_NAME_ONLY and live_skill_overrides.get(name) == "name-only":
                    live_skill_overrides[name] = state
                live_skill_overrides.setdefault(name, state)

    permissions = data.setdefault("permissions", {})
    allowed = permissions.setdefault("allow", [])
    if isinstance(allowed, list):
        allowed[:] = [value for value in allowed if value != "Bash(google-chrome:*)"]
        if template is not None:
            managed_allowed = template.get("permissions", {}).get("allow", [])
            if isinstance(managed_allowed, list):
                for rule in managed_allowed:
                    if rule not in allowed:
                        allowed.append(rule)
    denied = permissions.setdefault("deny", [])
    if isinstance(denied, list):
        denied[:] = [rule for rule in denied if rule not in deprecated_deny_rules]
        for rule in protected_deny_rules:
            if rule not in denied:
                denied.append(rule)

    # Bound MCP tool calls so a hung/unresponsive MCP server can't freeze a whole
    # turn forever (stdio idle default is 30 min — that's how a turn hung silently).
    env = data.setdefault("env", {})
    if isinstance(env, dict):
        env.setdefault("MCP_TOOL_TIMEOUT", "180000")            # 3 min hard cap / call
        env.setdefault("CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT", "120000")  # 2 min no-progress
        # Owner, 03.10.2026: the CLI updates only when we roll a version out (first two agents, then
        # the rest by hand); 2.1.288 arrived overnight by itself. An operator's own value is kept.
        env.setdefault("DISABLE_AUTOUPDATER", "1")
        # Owner, 23.10.2026: nothing the model is shown may be cut. Command output over 30 000 characters reached
        # One agent cut (a full context check printed ~35 000); CLI 2.1.288 reads this when bashOutputMaxChars is unset.
        env.setdefault("BASH_MAX_OUTPUT_LENGTH", "128000")

    # Owner, 23.11.2026: «мы же чинили, чтобы воркеры и субагенты видели правила». The CLI keeps its own memory per
    # working folder. The main session runs in ~/obsidian-vault and writes the owner's corrections there; scheduled
    # tasks run in ~/.atarax/agent-task, so neither they nor the helpers they start ever loaded them (one agent 16-23.11:
    # 0 of 300 such helper runs, against 156 of 156 helpers of the main session). Every session of the agent now uses
    # the main session's folder: the CLI names it by the real path of the session's git root, each character outside
    # [A-Za-z0-9] a "-" (so a vault that is a link names the folder it leads to). Sessions of other chats switch this
    # memory off (native-profile.ts). An owner's own folder stays; one this kit wrote for an earlier home follows the home.
    # shortcut: the CLI cuts a name over 200 characters and adds a hash; an agent's home path never comes near that.
    vault = os.path.realpath(os.path.join(home, "obsidian-vault"))
    memory_folder = "~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", vault) + "/memory"
    current = data.get("autoMemoryDirectory")
    if current is None or re.fullmatch(r"~/\.claude/projects/[A-Za-z0-9-]+-obsidian-vault/memory", str(current)):
        data["autoMemoryDirectory"] = memory_folder

    rendered = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(rendered)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, original.st_mode & 0o777)
        if hasattr(os, "chown"):
            os.chown(temporary, original.st_uid, original.st_gid)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3, 4):
        raise SystemExit(
            "Usage: migrate-settings.py <settings.json> "
            "[managed-template.json] [managed-plugins.json]"
        )
    migrate(
        Path(sys.argv[1]),
        Path(sys.argv[2]) if len(sys.argv) >= 3 else None,
        Path(sys.argv[3]) if len(sys.argv) == 4 else None,
    )
