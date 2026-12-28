"""
task — delegate a scoped job to a sub-agent with a fresh context.

The sub-agent shares the provider, tools and permission state of the parent
but starts with an empty message history, so long searches don't pollute the
main conversation.
"""

from typing import Any, Dict

from .base import Tool, ToolContext, ToolResult, load_prompt

MAX_SUBAGENT_STEPS = 30

SUBAGENT_PROMPT = """You are a sub-agent working on one scoped task for another agent.

Work autonomously with the tools available. When you are done, reply with a
single final message that fully answers the task — the parent agent sees only
that message, not your tool calls. Be specific: include file paths, line
numbers, exact commands and concrete findings rather than summaries.
"""


def new_subagent(ctx, **options):
    """Isolate history while sharing the turn's interrupt and activity counters."""
    from ..agent import Agent

    sub = Agent(cwd=ctx.cwd, **options)
    sub.ctx.subagent_depth = getattr(ctx, "subagent_depth", 0) + 1
    sub.ctx.aborted = ctx.aborted
    # Same counters as the parent, so the footer sees nested activity.
    sub.ctx.activity = ctx.activity
    sub.ctx.activity_since = ctx.activity_since
    sub.ctx.activity_detail = ctx.activity_detail
    sub.ctx.activity_lock = ctx.activity_lock
    return sub


def _run_sub(sub, args, label, ctx):
    return sub.run(args["prompt"], on_text=None,
                   on_event=lambda kind, payload: ctx.on_progress(
                       f"  task[{label}] {kind}: {payload}"
                       if kind == "tool" else ""))


class TaskTool(Tool):
    name = "task"
    description = load_prompt("task.txt")
    permission = "task"
    parameters = {
        "type": "object",
        "properties": {
            "description": {"type": "string",
                            "description": "A short (3-5 word) description of the task"},
            "prompt": {"type": "string",
                       "description": "The task for the agent to perform"},
            "subagent_type": {
                "type": "string",
                "description": "Which named subagent runs the task: "
                               "'general' (search, may run commands) or "
                               "'explore' (read-only locator). Custom "
                               "subagents from .haikode/agent/ work too. "
                               "Defaults to a generic subagent with the "
                               "caller's tools."},
            "model": {
                "type": "string",
                "description": "Optional model for this one call, as "
                               "'provider/model-id' or a bare model id on "
                               "the current provider. Overrides the "
                               "subagent definition's own model; omit to "
                               "use that, or inherit the session's. An "
                               "unconfigured provider fails the call."},
        },
        "required": ["description", "prompt"],
    }

    def execute(self, args: Dict[str, Any], ctx: ToolContext) -> ToolResult:
        parent = getattr(ctx, "agent", None)
        if parent is None:
            raise RuntimeError("task tool requires an agent context")
        depth = getattr(ctx, "subagent_depth", 0)
        if depth >= 2:
            raise RuntimeError("task tool cannot nest more than 2 levels deep")

        label = args["description"]
        ctx.on_progress(f"task: {label}")

        # A named subagent brings its own tool list, permissions and prompt
        # through the same registry machinery an agent switch uses — plan
        # mode's prompt depends on `explore` existing here (issue #2). An
        # unknown name degrades to the generic subagent rather than failing
        # the call: the model is following instructions from a prompt that
        # may be newer or older than the local registry.
        type_name = str(args.get("subagent_type", "") or "").strip()
        registry = getattr(parent, "_registry", None)
        defn = None
        if type_name and registry is not None:
            candidate = registry.get(type_name)
            if candidate is not None and candidate.mode in ("subagent", "all"):
                defn = candidate

        # Model resolution, most specific wins: the call's `model` argument,
        # then the definition's pin (`model: kimi/k3`, any configured
        # provider), then the parent's own. Cross-provider needs a sibling
        # client from the session's factory; failure is loud, never a silent
        # fallback: a QA verdict from the wrong model masquerading as the
        # requested one is worse than no verdict.
        provider = parent.provider
        model = parent.model
        wanted = str(args.get("model", "") or "").strip()
        source = "the task call"
        if not wanted and defn is not None:
            wanted = (defn.model or "").strip()
            source = "subagent '%s'" % defn.name
        if wanted:
            head, sep, tail = wanted.partition("/")
            want_provider, want_model = ((head.strip(), tail.strip())
                                         if sep and tail else ("", wanted))
            current = str(getattr(provider, "name", "") or "")
            if want_provider and want_provider != current:
                factory = getattr(parent, "provider_factory", None)
                if not callable(factory):
                    raise RuntimeError(
                        "%s pins %s/%s, but this session cannot build "
                        "other providers"
                        % (source, want_provider, want_model))
                try:
                    provider = factory(want_provider)
                except Exception as exc:
                    raise RuntimeError(
                        "%s pins provider '%s', which is not available: %s"
                        % (source, want_provider, exc))
                # The user's interrupt must reach the sibling client too.
                abort = getattr(parent.provider, "abort", None)
                if abort is not None and hasattr(provider, "abort"):
                    provider.abort = abort
            model = want_model

        sub = new_subagent(
            ctx,
            provider=provider,
            model=model,
            permissions=ctx.permissions,
            max_steps=MAX_SUBAGENT_STEPS,
            system_prompt=SUBAGENT_PROMPT,
            tool_names=[n for n in parent.tools if n != "task"],
            agent_name=defn.name if defn is not None else "",
            registry=registry if defn is not None else None,
        )
        # Constructing with agent_name applies the definition, whose own
        # `model:` would overwrite a per-call override. The resolution above
        # already encoded the full precedence (call > definition > inherit),
        # so it is re-asserted here.
        sub.model = model
        # Serial calls share the original snapshots, including on failure.
        # A later task must not replace an earlier pre-turn original.
        sub.ctx.modified_files = ctx.modified_files
        sub.ctx.read_files = ctx.read_files
        token = ctx.activity_begin("agent", label)
        try:
            result = _run_sub(sub, args, label, ctx)
        finally:
            ctx.activity_end("agent", token)

        # Agent.run() absorbs its own ToolAborted so the sub-agent's history
        # stays well-formed, and it returns whatever text it had. Without this
        # the parent would record an interrupted delegation as a completed tool
        # call reading "(no result)" and take another provider step; the shared
        # abort Event is exactly what makes the check reliable here.
        ctx.check_abort()
        return ToolResult(title=label, output=result or "(no result)",
                          metadata={"steps": sub.steps_used})
