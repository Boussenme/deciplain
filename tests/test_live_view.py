"""What the chat shows while work is running: who works, the last steps, and the files so far."""

from __future__ import annotations

import unittest
from typing import Any, Dict

from integration import live_view


def _tool(name: str, path: str = "", **more: Any) -> Dict[str, Any]:
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": {**({"file_path": path} if path else {}), **more}}]}}


class StepsTests(unittest.TestCase):
    def steps(self, raw: Any) -> Any:
        return list(live_view._steps_of(raw, "/state/copy/workspace"))

    def test_steps_of_the_coding_tools(self) -> None:
        self.assertEqual(self.steps(_tool("Write", "/workspace/src/a.py")), [("does", "Wrote src/a.py")])
        self.assertEqual(self.steps(_tool("Edit", "/state/copy/workspace/src/a.py")), [("does", "Changed src/a.py")])
        self.assertEqual(self.steps(_tool("Grep", pattern="x")), [("does", "Looked through the files")])
        self.assertEqual(self.steps(_tool("Read", "/home/someone/private/notes.txt")), [("does", "Read notes.txt")])
        self.assertEqual(self.steps({"type": "assistant", "message": {"content": [{"type": "text", "text": " First the\n data. "}]}}), [("says", "First the data.")])
        codex = {"type": "item.completed", "item": {"type": "file_change", "changes": [{"path": "src/a.py", "kind": "add"}, {"path": "b.py", "kind": "update"}]}}
        self.assertEqual(self.steps(codex), [("does", "Wrote src/a.py"), ("does", "Changed b.py")])
        self.assertEqual(self.steps({"type": "item.completed", "item": {"type": "command_execution", "command": "secret"}}), [("does", "Ran a command")])

    def test_anything_unexpected_is_no_step(self) -> None:
        for raw in ({}, {"type": "assistant", "message": "x"}, {"type": "assistant", "message": {"content": "x"}}, {"type": "assistant", "message": {"content": [1, {"type": "tool_use", "input": 3}]}},
                    {"type": "user", "message": {"content": [{"type": "text", "text": "a tool's answer"}]}}, {"type": "item.completed", "item": {"type": "file_change", "changes": [None]}}):
            self.assertEqual(self.steps(raw), [], raw)


if __name__ == "__main__":
    unittest.main()
