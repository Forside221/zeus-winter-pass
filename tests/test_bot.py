import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from app import main as bot
from app.faceit_client import FaceitAccount
from app.level_checks import RULES, TOTALS


class BotFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.multiple(
            bot,
            DB=str(Path(self.tmp.name) / "bot.db"),
            TOKEN="telegram-test",
            ADMIN_CHAT="-1001",
            FACEIT_API_KEY="faceit-test",
            ADMIN_PASSWORD="staff-test",
            ADMIN_USERS={},
        ))
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=bot.app),
            base_url="https://winter.example",
        )
        self.addAsyncCleanup(self.api.aclose)
        bot.setup()
        self.seq = 0

    async def send(self, text="", uid=101, **fields):
        self.seq += 1
        await bot.update({
            "update_id": self.seq,
            "message": {
                "chat": {"id": uid, "type": "private"},
                "from": {"id": uid, "first_name": "Player"},
                "text": text,
                **fields,
            },
        })

    def one(self, query, args=()):
        with bot.connect() as conn:
            return conn.execute(query, args).fetchone()

    def messages(self, chat=101):
        with bot.connect() as conn:
            return [payload["text"] for row in conn.execute("SELECT payload FROM outbox ORDER BY id")
                    if (payload := json.loads(row[0]))["chat_id"] == chat]

    async def register(self):
        await self.send("/start")
        await self.send("Roziman")
        await self.send(contact={"user_id": 101, "phone_number": "+998900000000"})
        await self.send("player1")
        await self.send("Loginni tasdiqlash")
        with patch.object(bot, "verify_faceit_account", AsyncMock(
            return_value=FaceitAccount("faceit-player-1", "player1", 100)
        )):
            await self.send("https://www.faceit.com/en/players/player1")

    async def test_registration_links_only_faceit_and_starts_pass(self):
        await self.register()
        participant = self.one("SELECT * FROM people WHERE tg=101")
        self.assertEqual((participant["status"], participant["step"], participant["level"]),
                         ("active", None, 1))
        self.assertEqual(participant["faceit_id"], "faceit-player-1")
        self.assertEqual(participant["icafe_login"], "player1")
        self.assertIn("ro‘yxatdan o‘tish yakunlandi", self.messages()[-1])
        self.assertEqual(bot.AUTO, set(range(1, 46)))

    async def test_faceit_match_completes_level_and_creates_manual_reward(self):
        await self.register()
        with bot.connect() as conn:
            conn.execute("UPDATE people SET level=2 WHERE tg=101")
            conn.execute("INSERT INTO progress(person,level,at) VALUES(1,1,?)", (bot.stamp(),))
        with patch.object(bot, "eligible_matches", AsyncMock(return_value=[
            ("faceit-match-1", {"Result": 1}),
            ("faceit-match-2", {"Result": 1}),
        ])):
            await self.send("/check")
        self.assertEqual(self.one("SELECT level FROM people WHERE tg=101")[0], 3)
        self.assertEqual(tuple(self.one("SELECT amount,status FROM rewards")), (10000, "pending"))
        self.assertEqual(self.one("SELECT count(*) FROM progress")[0], 2)

    async def test_reward_payment_requires_admin_and_is_manual(self):
        await self.register()
        with bot.connect() as conn:
            conn.execute("INSERT INTO rewards(person,level,amount,due) VALUES(1,1,10000,?)", (bot.stamp(),))
        denied = await self.api.post("/api/admin/rewards/1/paid")
        self.assertEqual(denied.status_code, 401)
        paid = await self.api.post("/api/admin/rewards/1/paid", auth=("admin", "staff-test"))
        self.assertEqual(paid.status_code, 200)
        duplicate = await self.api.post("/api/admin/rewards/1/paid", auth=("admin", "staff-test"))
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(self.one("SELECT status FROM rewards WHERE id=1")[0], "paid")

    async def test_health_and_admin_access(self):
        health = (await self.api.get("/health")).json()
        self.assertTrue(health["registration_ready"])
        self.assertTrue(health["faceit_api_configured"])
        self.assertFalse(health["full_automation_ready"])
        self.assertFalse(health["faceit_task_stats_validated"])
        self.assertFalse(health["icafe_api_required"])
        self.assertTrue(health["manual_reward_payout"])
        self.assertEqual((await self.api.get("/admin")).status_code, 401)
        self.assertEqual((await self.api.get("/api/admin/participants", auth=("admin", "staff-test"))).status_code, 200)

    async def test_every_task_uses_faceit_and_is_configured(self):
        with open(Path(bot.BASE) / "tasks.json", encoding="utf-8") as fh:
            tasks = json.load(fh)
        self.assertEqual(len(tasks), 45)
        self.assertTrue(all("faceit" in task["task"].casefold() for task in tasks))
        self.assertEqual(bot.AUTO, set(RULES) | set(TOTALS))
        self.assertEqual(bot.AUTO, set(range(1, 46)))


if __name__ == "__main__":
    unittest.main()
