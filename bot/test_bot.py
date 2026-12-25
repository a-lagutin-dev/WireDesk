import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import agent
import bot

KEY = base64.b64encode(bytes(range(1, 33))).decode()
KEY2 = base64.b64encode(bytes(range(2, 34))).decode()


class TelegramTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.changes = []

        def telegram(method, **kw):
            if method == "sendMessage":
                self.sent.append(kw)
                return {"message_id": len(self.sent)}

        def ask(target, req):
            if req["action"] == "health":
                return dict(mode="qwdtt", load=1, uptime=10000, ram=20, disk=30)
            if req["action"] == "list":
                return [dict(id="abc", name="Phone", paused=False)]
            self.changes.append(req)
            return True

        self.bot = bot.Panel(123, {"VPS": "local"}, telegram, ask)
        self.msg = {
            "from": {"id": 123},
            "chat": {"type": "private", "id": 123},
            "text": "/start",
        }

    def click(self, index):
        data = self.sent[-1]["reply_markup"]["inline_keyboard"][index][0][
            "callback_data"
        ]
        cb = {
            "callback_query": {
                "data": data,
                "id": "x",
                "message": self.msg,
                "from": self.msg["from"],
            }
        }
        self.bot.process(cb)
        return cb

    def test_owner(self):
        self.bot.process({"message": dict(self.msg, chat={"id": 123, "type": "group"})})
        self.bot.process({"message": dict(self.msg, **{"from": {"id": 1}})})
        self.assertFalse(self.sent)

    def test_pause(self):
        self.bot.process({"message": self.msg})
        for i in [0, 0, 0, 0]:
            self.click(i)
        self.assertFalse(self.changes)
        update = self.click(0)
        self.bot.process(update)
        self.assertEqual(self.changes, [dict(action="pause", id="abc")])

    def test_timeout(self):
        self.bot.home()
        for i in [0, 0, 0, 0]:
            self.click(i)
        with patch("bot.time.monotonic", return_value=10**14):
            self.click(0)
        self.assertFalse(self.changes)

    def test_create(self):
        self.bot.home()
        for i in [0, 0, 1]:
            self.click(i)
        self.bot.process(
            {
                "message": dict(
                    self.msg,
                    text="Телефон | 14 | 2",
                    reply_to_message={"message_id": len(self.sent)},
                )
            }
        )
        self.assertFalse(self.changes)
        self.click(0)
        self.assertEqual(self.changes[0]["days"], 14)
        self.assertEqual(self.changes[0]["action"], "create")


class HelperTests(unittest.TestCase):
    def test_private(self):
        with patch(
            "agent.api",
            return_value=[
                {"label": "x", "password": "sensitive", "diag_key": "hidden"}
            ],
        ):
            data = json.dumps(agent.subscription({}, dict(action="list")))
            self.assertNotIn("sensitive", data)
            self.assertNotIn("hidden", data)

    def test_reject(self):
        for req in [dict(action="restart", unit="foo.service"), dict(action="shell")]:
            with self.assertRaises(ValueError):
                agent.dispatch({"mode": "wg", "interface": "wg0"}, req)

    def test_peer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wg0.conf"
            config = (
                "[Interface]\nAddress = 10.1.1.1/24\n\n[Peer]\nPublicKey = "
                + KEY
                + "\nAllowedIPs = 10.1.1.2/32\n"
            )
            reserve = "# WireDesk-paused " + KEY2 + " 10.1.1.3/32\n"

            def pause():
                agent.change_peer(
                    "wg", "wg0", path, dict(action="pause", id=agent.ident(KEY))
                )

            with patch(
                "agent.table", return_value={KEY: ["10.1.1.2/32"]}
            ) as table, patch("agent.run") as run:
                path.write_text(config + "PresharedKey = hidden\n")
                with self.assertRaises(ValueError):
                    pause()
                path.write_text(config + reserve)
                run.side_effect = RuntimeError()
                with self.assertRaises(RuntimeError):
                    pause()
                self.assertEqual(path.read_text(), config + reserve)
                run.side_effect = None
                pause()
                self.assertEqual(len(agent.paused(path.read_text())), 2)
                table.return_value = {}
                run.return_value = "inet 10.1.1.1/24"
                agent.change_peer(
                    "wg", "wg0", path, dict(action="resume", id=agent.ident(KEY))
                )
                self.assertIn("PublicKey = " + KEY, path.read_text())
                self.assertIn(reserve, path.read_text())
                run.assert_called_with(
                    "wg", "set", "wg0", "peer", KEY, "allowed-ips", "10.1.1.2/32"
                )


class AliasTests(unittest.TestCase):
    def test_local_alias(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "bot.ALIASES", Path(tmp) / "names.json"
        ):
            panel = bot.Panel(123, {"VPS": "local"}, lambda *a, **kw: {})
            panel.perform(
                ("execute", "VPS", dict(action="alias", id="peer", label="Телефон"))
            )
            other = bot.Panel(123, {"VPS": "local"}, None)
            self.assertEqual(other.names, {"local/peer": "Телефон"})
