"""A project about rate limits is ordinary work: only what a coding tool says about itself means that its own limit is reached.

Found on 29 December 2026: Claude Code built a whole blog, one of its files handled "rate limit" answers, and the finished work was
treated as "limit reached"."""
import json
import unittest

from integration.antigravity_adapter import AntigravityAgentAdapter
from integration.claude_code_adapter import ClaudeCodeAgentAdapter
from integration.codex_adapter import CodexAgentAdapter

CODE = "if (response.status === 429) throw new Error('rate limit: usage limit reached, too many requests')"


def events(adapter, *objects):
    return [adapter.parse_event_line(o if isinstance(o, str) else json.dumps(o), i + 1) for i, o in enumerate(objects)]


class OnlyTheToolSpeaksAboutItsLimit(unittest.TestCase):
    def setUp(self) -> None:
        self.claude = ClaudeCodeAgentAdapter(executable="/bin/true")
        self.codex = CodexAgentAdapter(executable="/bin/true")
        self.agy = AntigravityAgentAdapter(executable="/bin/true")
        self.writes = {"type": "assistant", "message": {"model": "claude-opus-5-6", "content": [{"type": "tool_use", "name": "Write", "input": {"content": CODE}}]}}
        self.reads = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "Rate limits: HTTP 429 means too many requests"}]}}

    def test_claude_code_about_limits_is_ordinary_work(self) -> None:
        done = {"type": "result", "subtype": "success", "is_error": False, "result": "I built the blog. " + "It waits when the rate limit is reached. " * 12}
        for last, code in ((done, 0), ({**done, "result": "Done."}, 0)):
            self.assertEqual(self.claude.detect_usage_limit(events(self.claude, self.writes, self.reads, last), "", code), (False, None))
        # Stopped for another reason: still not a limit.
        broke = {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "The process ended."}
        self.assertFalse(self.claude.detect_usage_limit(events(self.claude, self.writes, self.reads, broke), "", 1)[0])
        self.assertFalse(self.claude.detect_usage_limit(events(self.claude, self.writes, self.reads), "", None)[0])
        # A short wait for the provider on the way, and then a good end.
        retry = {"type": "system", "subtype": "api_retry", "error": "rate_limit"}
        self.assertFalse(self.claude.detect_usage_limit(events(self.claude, retry, self.writes, done), "rate limit, trying again", 0)[0])

    def test_claude_real_limits_are_still_seen(self) -> None:
        said = "You've hit your limit · resets at 7pm"
        for obj, code in (({"type": "result", "subtype": "success", "is_error": True, "result": said}, 1),
                          ({"type": "result", "subtype": "success", "is_error": False, "result": said}, 0),
                          ({"type": "assistant", "error": "rate_limit", "message": {"model": "<synthetic>", "content": [{"type": "text", "text": said}]}}, 1),
                          ({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": 1799999999}}, 1),
                          (said, 1)):
            self.assertTrue(self.claude.detect_usage_limit(events(self.claude, self.writes, obj), "", code)[0], obj)
        self.assertTrue(self.claude.detect_usage_limit(events(self.claude, self.writes), "usage limit reached", 1)[0])

    def test_codex(self) -> None:
        item = {"type": "item.completed", "item": {"type": "command_execution", "aggregated_output": CODE}}
        self.assertFalse(self.codex.detect_usage_limit(events(self.codex, item, {"type": "turn.completed"}), "", 0)[0])
        self.assertFalse(self.codex.detect_usage_limit(events(self.codex, item, {"type": "turn.failed", "error": {"message": "stream ended"}}), "", 1)[0])
        for obj in ({"type": "turn.failed", "error": {"message": "You've hit your usage limit."}}, {"type": "error", "message": "usage limit reached"}):
            self.assertTrue(self.codex.detect_usage_limit(events(self.codex, item, obj), "", 1)[0], obj)

    def test_antigravity(self) -> None:
        tool = {"event": "step_update", "step_update": {"step_type": "TOOL", "state": "ERROR", "tool_info": {"name": "read_url", "error": {"message": "HTTP 429 too many requests"}}}}
        ok = {"event": "result", "result": {"status": "SUCCESS", "response": "Done"}}
        self.assertFalse(self.agy.detect_usage_limit(events(self.agy, tool, ok), "", 0)[0])
        self.assertTrue(self.agy.detect_usage_limit(events(self.agy, {"event": "result", "result": {"status": "ERROR", "error": "RESOURCE_EXHAUSTED"}}), "", 1)[0])


if __name__ == "__main__":
    unittest.main()
