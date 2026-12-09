import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet

os.environ.setdefault("DB_PATH", os.path.join(tempfile.gettempdir(), "zeus-import.db"))
from app import main as bot
from app.cs2_history import get_next_match_code, SteamHistoryError
from app.faceit_client import verify_account, FaceitAccount, FaceitError
from app.level_checks import RULES, TOTALS, decisive_win, eligible_matches, evaluate
from app.steam_secrets import decrypt_auth_code, normalize_auth_code

STEAM = "76561190000000001"
AUTH = "ABCD-EFGHJ-KLMN"
SHARE = "CSGO-AbcDe-FghJK-LmNop-QrsTu-VwXyZ"
ORIGIN = 'https://winter.example'
TASHKENT = ZoneInfo('Asia/Tashkent')


class Flow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = dict(FERNET_KEY=Fernet.generate_key().decode(), STEAM_WEB_API_KEY='fixture')
        self.enterContext(patch.dict(os.environ,env))
        self.enterContext(patch.multiple(bot,DB=str(Path(tmp.name)/'bot.db'),TOKEN='fixture',ADMIN_CHAT='-1001',
                         PUBLIC_BASE_URL=ORIGIN,FACEIT_API_KEY='fixture',ADMIN_PASSWORD='staff-test',ADMIN_USERS={}))
        self.api = httpx.AsyncClient(transport=httpx.ASGITransport(app=bot.app),base_url=ORIGIN)
        self.addAsyncCleanup(self.api.aclose)
        bot.setup()
        self.seq = 0
        self.auth = ('admin','staff-test')

    async def send(self,text='',uid=101,update_id=None,**fields):
        self.seq+=1
        await bot.update({'update_id':self.seq if update_id is None else update_id,
                          'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid,'first_name':'O‘yinchi'},
                                     'text':text,**fields}})

    def one(self,query,args=()):
        with bot.connect() as c:
            return c.execute(query,args).fetchone()

    def messages(self,chat):
        with bot.connect() as c:
            return [j['text'] for row in c.execute('SELECT payload FROM outbox ORDER BY id') if (j:=json.loads(row[0]))['chat_id']==chat]

    async def start(self,uid=101):
        await self.send('/start',uid)
        await self.send('Roziman',uid)
        await self.send(uid=uid,contact={'user_id':uid,'phone_number':'000'})

    def active(self,level):
        with bot.connect() as c:
            c.execute("""INSERT INTO people(tg,name,icafe_login,level,status,terms_accepted,approved,faceit_id)
                         VALUES(101,'O‘yinchi','player1',?,'active',?,?,'p1')""",(level,bot.stamp(),bot.stamp()))

    async def post_staff(self,path,**data):
        return await self.api.post('/api/admin/'+path,json=data,auth=self.auth)

    async def test_registration_telegram_steam_web_and_level_one(self):
        await self.send('/start')
        self.assertIn('almashtirib',self.messages(101)[-1])
        await self.send('/agree')
        await self.send(contact={'user_id':202,'phone_number':'000'})
        self.assertIsNone(self.one('select phone from people')[0])
        await self.send(contact={'user_id':101,'phone_number':'000'})
        await self.send('/task')
        self.assertIn('iCafe',self.messages(101)[-1])
        await self.send('player0')
        await self.send('Qayta kiritish')
        await self.send('player1')
        await self.send('Loginni tasdiqlash')
        await self.send('invalid link')
        self.assertIn('https://',self.messages(101)[-1])
        account=FaceitAccount('p1','test',STEAM,100)
        with patch.object(bot,'verify_faceit_account',AsyncMock(return_value=account)):
            await self.send('https://www.faceit.com/en/players/test')
        with patch.object(bot,'resolve_steam_profile',new_callable=AsyncMock,side_effect=["76561190000000002",STEAM]):
            await self.send('https://steamcommunity.com/profiles/76561190000000002')
            self.assertIn('mos kelmadi',self.messages(101)[-1])
            await self.send('https://steamcommunity.com/profiles/'+STEAM)
        token=self.messages(101)[-1].split('#')[1]
        headers={'Origin':ORIGIN}
        r=await self.api.post('/api/connect/session',json={'token':token},headers=headers)
        self.assertEqual(r.status_code,200)
        self.assertEqual((await self.api.post('/connect/steam-login',headers=headers)).status_code,404)
        with patch.object(bot,'get_next_match_code',new_callable=AsyncMock) as valve:
            r=await self.api.post('/api/connect/steam',headers=headers,json={'auth_code':AUTH,'match_code':SHARE})
            self.assertEqual(r.status_code,200,r.text)
            valve.assert_awaited_once_with(STEAM,AUTH,SHARE)
        p=self.one('select * from people')
        self.assertEqual((p['status'],p['steam_id'],p['match_cursor']),('active',STEAM,SHARE))
        self.assertEqual(decrypt_auth_code(p['steam_auth_encrypted']),AUTH)
        self.assertNotEqual(p['steam_auth_encrypted'],AUTH)
        self.assertEqual((await self.api.post('/api/connect/session',json={'token':token},headers=headers)).status_code,410)
        await self.send('✅ Tekshirish')
        await self.send('✅ Tekshirish')
        self.assertEqual(self.one('select level from people')[0],2)
        self.assertEqual(self.one('select count(*) from rewards')[0],0)
        self.assertEqual(self.one('select count(*) from progress')[0],1)

    async def test_consent_old_draft_and_duplicate_icafe(self):
        await self.start()
        await self.send('player1')
        bot.setup()
        await self.send('/start')
        self.assertIn('player1',self.messages(101)[-1])
        await self.send('/confirm')
        await self.start(102)
        await self.send('PLAYER1',102)
        self.assertIsNone(self.one('select icafe_login from people where tg=102')[0])
        with bot.connect() as c: c.execute("update people set terms_accepted=NULL where tg=101")
        await self.send('/status')
        self.assertIn('Roziman',self.messages(101)[-1])
        await self.send('/agree')
        self.assertIn('FACEIT',self.messages(101)[-1])

    async def test_link_expiry_origin_and_account_lock(self):
        self.active(3)
        with bot.connect() as c:
            c.execute('update people set steam_id=?, faceit_steam_id=?',(STEAM,STEAM))
            token=bot.issue_connect_token(c,1)
            c.execute("update steam_connect_tokens set steam_id='76561190000000002'")
        self.assertEqual((await self.api.post('/api/connect/session',json={'token':token})).status_code,403)
        self.assertEqual((await self.api.post('/api/connect/session',json={'token':token},headers={'Origin':ORIGIN})).status_code,200)
        r=await self.api.post('/api/connect/steam',headers={'Origin':ORIGIN},json={'auth_code':AUTH,'match_code':SHARE})
        self.assertEqual(r.status_code,409)
        with bot.connect() as c: c.execute("update steam_connect_tokens set expires='2000'")
        self.assertEqual((await self.api.get('/api/connect/status')).status_code,401)

    async def test_no_manual_review_or_upload(self):
        self.active(2)
        await self.send('/submit')
        await self.send(photo=[{'file_id':'fixture'}])
        self.assertEqual(self.one('select count(*) from submissions')[0],0)
        self.assertEqual(self.one('select waiting from people')[0],0)
        for path in ('submissions/1/review','participants/1/approve','participants/1/reject'):
            self.assertEqual((await self.post_staff(path,status='approved')).status_code,404)
        page=(await self.api.get('/admin',auth=self.auth)).text
        self.assertNotIn('data-review',page)
        self.assertNotIn('data-reg',page)
        self.assertIn('Balansga o‘tkazildi',page)

    async def test_automatic_premier_and_manual_payout(self):
        self.active(2)
        with patch.object(bot,'premier_matches',AsyncMock(return_value=[('steam:1',{'Completed':1}),('steam:2',{'Completed':1})])):
            await self.send('/check')
        self.assertEqual(self.one('select level from people')[0],3)
        self.assertIn('24 soat',self.messages(101)[-1])
        self.assertEqual((await self.post_staff('rewards/1/paid')).status_code,200)
        self.assertEqual((await self.post_staff('rewards/1/paid')).status_code,409)

    async def test_legacy_evidence_retired_without_reward(self):
        self.active(2)
        with bot.connect() as c:
            c.execute("UPDATE people SET waiting=1")
            sid=c.execute("INSERT INTO submissions(person,level,kind,sent) VALUES(1,2,'photo',?)",(bot.stamp(),)).lastrowid
            c.execute("INSERT INTO used VALUES(1,'legacy',?)",(sid,))
        bot.setup()
        bot.setup()
        self.assertEqual(self.one('select status from submissions')[0],'superseded')
        self.assertEqual(self.one('select waiting from people')[0],0)
        self.assertEqual(self.one('select level from people')[0],2)
        self.assertEqual(self.one('select count(*) from rewards')[0],0)
        self.assertEqual(self.one('select count(*) from used')[0],0)

    async def test_premier_failure_preserves_progress(self):
        self.active(2)
        with patch.object(bot,'premier_matches',side_effect=SteamHistoryError('details_pending','Natija kutilmoqda.')):
            await self.send('/check')
        self.assertEqual(self.one('select level from people')[0],2)
        self.assertEqual(self.one('select count(*) from rewards')[0],0)
        self.assertNotIn('/submit',self.messages(101)[-1])

    async def test_all_levels_rewards_and_finish(self):
        self.active(1)
        self.assertEqual(bot.AUTO,set(range(1,46)))
        for level in range(1,46):
            await self.send('/task')
            self.assertIn(f'{level}-daraja',self.messages(101)[-1])
            if level in bot.AUTO:
                stats={'Kills':200,'Triple Kills':10,'Quadro Kills':10,'Penta Kills':10}
                stats.update(RULES.get(level,(0,False,{}))[2])
                if level==6: stats.update({'Bomb planted':5,'Bomb defused':3})
                if level in (20,22): stats.update({'1v1Wins':2,'1v2Wins':1})
                games=[(f'{level}-{i}',stats) for i in range(10)]
                with patch.object(bot,'eligible_matches',AsyncMock(return_value=games)), patch.object(bot,'premier_matches',AsyncMock(return_value=games)):
                    await self.send('/check')
            self.assertEqual(self.one('select level from people')[0],level+1,level)
        self.assertEqual(self.one('select status from people')[0],'completed')
        self.assertEqual(tuple(self.one('select count(*),sum(amount) from rewards')),(44,sum(t['reward_uzs'] for t in bot.TASKS)))
        await self.send('/check')
        await self.send('/task')
        await self.send('/leaderboard')
        self.assertIn('yakunlangan',self.messages(101)[-1])
        self.assertEqual((await self.api.get('/leaderboard')).json()[0]['level'],45)

    async def test_report_cutoff_restart_retry_and_privacy(self):
        self.active(2)
        time=datetime(2026,12,8,4,tzinfo=TASHKENT)
        with bot.connect() as c:
            c.execute("insert into rewards(person,level,amount,due) values(1,2,10000,?)",(time.isoformat(),))
        bot.schedule_report(time-timedelta(seconds=1))
        self.assertFalse(self.messages('-1001'))
        bot.schedule_report(time)
        bot.setup()
        bot.schedule_report(time+timedelta(hours=2))
        self.assertEqual(len(self.messages('-1001')),1)
        self.assertIn('player1',self.messages('-1001')[0])
        self.assertIn('10 000',self.messages('-1001')[0])
        with patch.object(bot,'telegram',side_effect=httpx.ConnectError('offline')):
            await bot.deliver_one()
        self.assertEqual(self.one('select count(*) from outbox')[0],1)
        with bot.connect() as c: c.execute('update outbox set retry_at=0')
        with patch.object(bot,'telegram',new_callable=AsyncMock) as send:
            await bot.deliver_one()
            send.assert_awaited_once()
        self.assertEqual(self.one('select count(*) from outbox')[0],0)
        await self.post_staff('rewards/1/paid')
        bot.schedule_report(time+timedelta(days=1))
        self.assertIn('bonus yo‘q',self.messages('-1001')[-1])

    async def test_config_private_routes_and_offset(self):
        self.assertEqual((await self.api.get('/admin')).status_code,401)
        self.assertEqual((await self.api.get('/api/admin/participants')).status_code,401)
        with patch.object(bot,'STEAM_WEB_API_KEY','fixture'):
            self.assertTrue(bot.health()['registration_ready'])
        with patch.object(bot,'STEAM_WEB_API_KEY',''):
            self.assertFalse(bot.health()['registration_ready'])
        await self.send('/start')
        first=len(self.messages(101))
        await self.send('/start',update_id=self.seq)
        self.assertEqual(len(self.messages(101)),first)
        await bot.update({'update_id':100,'message':{'chat':{'id':123,'type':'group'}}})
        self.assertFalse(self.messages(123))

    async def test_automatic_check_api_failure_and_negative(self):
        self.active(3)
        with patch.object(bot,'eligible_matches',side_effect=FaceitError('timeout','Keyinroq urinib ko‘ring.')):
            await self.send('/check')
        with patch.object(bot,'eligible_matches',AsyncMock(return_value=[('1',{'Result':'0'})])):
            await self.send('/check')
        self.assertEqual(self.one('select level from people')[0],3)
        self.assertEqual(self.one('select count(*) from rewards')[0],0)

    async def test_steam_transport(self):
        normalize_auth_code(AUTH)
        for code,expected in ((202,True),(200,False),(403,'invalid_auth_code'),(412,'invalid_match_token'),(429,'steam_rate_limited')):
            def response(request):
                self.assertEqual(request.url.params['key'],'fixture')
                self.assertEqual(request.url.params['knowncode'],SHARE)
                return httpx.Response(code,json={'result':{'nextcode':SHARE}})
            async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as http:
                if isinstance(expected,bool):
                    self.assertEqual((await get_next_match_code(STEAM,AUTH,SHARE,http)).current,expected)
                else:
                    with self.assertRaises(SteamHistoryError) as err: await get_next_match_code(STEAM,AUTH,SHARE,http)
                    self.assertEqual(err.exception.code,expected)

    async def test_faceit_eligibility_and_threshold(self):
        for count in (99,100):
            def response(req):
                self.assertEqual(req.headers['Authorization'],'Bearer fixture')
                if req.url.path.endswith('/players'):
                    return httpx.Response(200,json={'player_id':'p1','games':{'cs2':{'game_player_id':STEAM}}})
                self.assertLess(int(req.url.params['to']),10**11)
                return httpx.Response(200,json={'items':[{'match_id':str(i)} for i in range(count)] if req.url.params['offset']=='0' else []})
            async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as http:
                params=('https://faceit.com/ru/players/Test',STEAM,'fixture',http)
                if count==99:
                    with self.assertRaises(FaceitError): await verify_account(*params)
                else: self.assertEqual((await verify_account(*params)).verified_matches,100)

    async def test_history_order_cutoff_and_used_matches(self):
        start=datetime.now(timezone.utc)-timedelta(hours=3)
        t=int(start.timestamp())+5
        history=[{'match_id':mid,'started_at':t+i,'finished_at':t+i+1} for i,mid in [(-10,'old'),(0,'used'),(2,'good'),(5,'missing')]]
        async def get(http,path,key,params):
            if path.endswith('/history'): return {'items':list(reversed(history))}
            return {'items':[{'stats':{'Match Id':mid,'Result':'1'}} for mid in ('old','used','good')]}
        with patch('app.level_checks._get_json',side_effect=get):
            matches=await eligible_matches('p1',start.isoformat(),'fixture',{'used'})
        self.assertEqual([mid for mid,_ in matches],['used','good','missing'])
        self.assertEqual(evaluate(12,matches),[])
        self.assertEqual(evaluate(12,[('a',{'Result':'1'}),('b',{}),('c',{'Result':'1'})]),[])
        self.assertEqual(evaluate(45,[('a',{'Kills':'25','ADR':'NaN','K/D Ratio':2,'Result':1})]),[])


    def test_decisive_win_checks_score_and_teammates(self):
        team={'team_stats':{'Final Score':'13'},'players':[{'player_id':f'p{i}','player_stats':{'Kills':str(k)}} for i,k in enumerate([24,20,19,14,8])]}
        opponent={'team_stats':{'Final Score':'6'},'players':[]}
        card={'rounds':[{'teams':[opponent,team]}]}
        self.assertTrue(decisive_win(card,'p1'))
        self.assertFalse(decisive_win(card,'p2'))
        opponent['team_stats']['Final Score']='7'
        self.assertFalse(decisive_win(card,'p1'))
        self.assertFalse(decisive_win({'rounds':[]},'p1'))

    async def test_group_report_pages_and_rate_limit(self):
        self.active(2)
        time=datetime(2026,12,8,6,tzinfo=TASHKENT)
        with bot.connect() as c:
            for level in range(2,46):
                c.execute("insert into rewards(person,level,amount,due) values(1,?,1000,?)",(level,(time-timedelta(days=1)).astimezone(timezone.utc).isoformat()))
        bot.schedule_report(time)
        pages=self.messages('-1001')
        self.assertGreater(len(pages),1)
        self.assertTrue(all(len(s)<=3500 for s in pages))
        self.assertIn('44 000',' '.join(pages))
        self.assertEqual(self.one("select count(*) from rewards where status='overdue'")[0],44)
        response=httpx.Response(429,json={'parameters':{'retry_after':30}},request=httpx.Request('POST',ORIGIN))
        error=httpx.HTTPStatusError('rate limit',request=response.request,response=response)
        with patch.object(bot,'telegram',side_effect=error):
            await bot.deliver_one()
        self.assertGreater(self.one('select retry_at from outbox order by id')[0],0)
        self.assertFalse(await bot.deliver_one())
        with bot.connect() as c: bot.enqueue(c,123,'Shaxsiy javob')
        with patch.object(bot,'telegram',new_callable=AsyncMock) as send:
            await bot.deliver_one()
            self.assertEqual(send.await_args.args[1]['chat_id'],123)

    async def test_failure_does_not_ack_or_advance(self):
        self.active(3)
        games=[('a',{'Result':1}),('b',{'Result':1})]
        with patch.object(bot,'eligible_matches',AsyncMock(return_value=games)), patch.object(bot,'advance',side_effect=RuntimeError('simulated interruption')):
            with self.assertRaises(RuntimeError):
                await self.send('/check',update_id=7)
        self.assertIsNone(self.one("select * from bot_state where key='update_offset'"))
        self.assertEqual(self.one('select count(*) from used')[0],0)
        with patch.object(bot,'eligible_matches',AsyncMock(return_value=games)):
            await self.send('/check',update_id=7)
            await self.send('/check',update_id=7)
        self.assertEqual(self.one('select level from people')[0],4)
        self.assertEqual(self.one('select count(*) from rewards')[0],1)

    async def test_invalid_credentials_and_media(self):
        self.active(2)
        with patch.dict(os.environ,FERNET_KEY='invalid'):
            self.assertFalse(bot.health()['registration_ready'])
        await self.send('/submit')
        await self.send(document={'file_id':'fixture','file_size':20971521})
        self.assertEqual(self.one('select count(*) from submissions')[0],0)
        self.assertIn('/check',self.messages(101)[-1])
        res=await self.api.get('/connect/steam-callback')
        self.assertEqual(res.status_code,404)


if __name__=='__main__':
    unittest.main()
