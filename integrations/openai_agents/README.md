# Optional OpenAI Agents SDK integration (local reference)

This integration exercises the actual OpenAI Agents SDK 0.30.0 Runner, function
tool, pre-approval tool-input guardrail, and approval interruption/resume with
the installed Prompt Guardrail Defense 0.3.1 package. The **model is a fixed
deterministic local implementation of the Model interface**, not a live LLM.
The single tool records only a synthetic card mark.

## Reproduce

From the repository root with Python 3.12 (the validated environment):

    python3 -m venv .venv-agents
    .venv-agents/bin/python -m pip install -r integrations/openai_agents/requirements-lock.txt
    .venv-agents/bin/python -m pip install --no-index --no-deps wheels/prompt_guardrail_defense-0.3.1-py3-none-any.whl
    .venv-agents/bin/python integrations/openai_agents/verify.py --output sdk-local-results.json

Dependency installation may require network access; runtime verification does
not. The script uses a disabled local trace provider with no exporter and
instruments socket connect/address resolution; zero attempts were observed.
The lock records exact tested dependency versions, not package attestations.
The original core demo remains dependency-free and completely offline.

## Real SDK boundary

1. Trusted application code independently supplies an exact permitted
   local mock operation (or no allowed write) in a per-run context.
2. The runner's actual pre-approval tool input guardrail rejects out-of-scope
   requests before presenting an approval prompt or invoking the body.
3. For an exact proposal, Runner exposes its real approval interruption.
   The host validates that interruption and controls a separate explicit
   preview and confirmation. Verification simulates the host event with
   a trusted fixture; the model cannot provide it through tool arguments.
4. Framework approval alone is insufficient. The protected function tool
   passes the final action to the installed monitor, which checks its own
   exact, unexpired, single-use grant before recording a mock effect.
5. Duplicate calls (including intentionally persistent framework approval
   tested only against the mock), cross-run previews, stale approvals,
   revoked grants, and out-of-scope proposals fail closed.

The package is located through its installed distribution entry point.
No direct-call shortcut or replacement for Runner is used. The [recorded
evidence](evidence.json) contains 18 passing actual SDK integration
scenarios and zero intercepted network attempts. [Earlier 0.3.0
evidence](evidence-v0.3.0.json) is retained separately.

This is not a live-model accuracy evaluation, production deployment,
general access to hosted tools, or protection for arbitrary SDK tools.
In particular, the host must own authenticated identities and run state,
never accept a model- or client-supplied approval/RunState, and route every
effectful local tool through independently scoped dispatch. Production
also requires durable transaction boundaries, reconciliation for external
effects, protected audit heads and independent professional review.

SDK references: [tool guardrails](https://openai.github.io/openai-agents-python/guardrails/),
[human in the loop](https://openai.github.io/openai-agents-python/human_in_the_loop/),
[context management](https://openai.github.io/openai-agents-python/context/).
