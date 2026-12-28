"""Run a disposable durable authorization flow, with no external I/O."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from durable import DurableStore, verify_audit

KEY = ("demo-principal", "reading-notice", 1)
ACTION = ("card-7", "reviewed")
CALL = {"tool":"mark","card":ACTION[0],"label":ACTION[1]}

def main():
    with TemporaryDirectory(prefix="guardrail-durable-") as root:
        db = Path(root)/"mock.db"
        host = DurableStore(db)
        host.register_task(*KEY, ACTION)
        tool = host.tool(*KEY)
        denied_content = host.reject_content(*KEY, CALL)
        before = tool.dispatch(CALL)
        assert host.status(*KEY)["effect_count"] == 0
        preview = host.preview(*KEY)
        # A local trusted host fixture simulates the separate user confirmation.
        assert preview is not None and host.approve(preview, True)
        restarted = DurableStore(db)
        recorded = restarted.tool(*KEY).dispatch(CALL)
        replay = DurableStore(db).tool(*KEY).dispatch(CALL)
        status = restarted.status(*KEY)
        audit = restarted.audit_envelope()
        assert (denied_content, before, recorded, replay) == (
            "deny_origin", "hold_approval", "recorded", "deny_closed")
        assert status["effect_count"] == 1 and verify_audit(audit, audit["head"])
        print(json.dumps({"status":"PASS", "content_proposal":denied_content,
                          "before_approval":before, "recorded_after_reopen":recorded,
                          "retry_after_reopen":replay, "synthetic_effects":status,
                          "audit_event_count":len(audit["events"]), "audit_consistent":True,
                          "scope":"local disposable mock tool; no production claims"}, indent=2))

if __name__ == "__main__":
    main()
