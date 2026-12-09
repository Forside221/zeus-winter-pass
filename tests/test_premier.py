import json
import os
import sqlite3
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import httpx

from app import premier
from app.cs2_history import NextMatch, SteamHistoryError
from app.level_checks import evaluate

STEAM = '76561190000000001'
SHARE = 'CSGO-AbcDe-FghJK-LmNop-QrsTu-VwXyZ'


def details(**changes):
    data = dict(share_code=SHARE, steam_id=STEAM, match_id='123', complete=True,
                mode='premier', started_at=100, finished_at=200, stats={'Result':1})
    return dict(data, **changes)


class Premier(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE people(id INTEGER PRIMARY KEY,match_cursor TEXT)')
        self.db.execute("INSERT INTO people VALUES(1,'initial')")
        self.person=dict(id=1,steam_id=STEAM,steam_auth_encrypted='encrypted',match_cursor='initial')
        self.enterContext(patch.dict(os.environ,CS2_DETAILS_URL='https://details.example',CS2_DETAILS_TOKEN='test'))
        self.enterContext(patch.object(premier,'decrypt_auth_code',return_value='auth'))

    def test_invalid_mode_identity_and_pending(self):
        for change in ({'mode':'unknown'},{'steam_id':'other'},{'share_code':'other'},
                       {'complete':False},{'stats':{'Result':True}},{'finished_at':float('inf')},
                       {'match_id':123},{'started_at':300}):
            with self.subTest(change=change),self.assertRaises(SteamHistoryError):
                premier.validate_details(details(**change),SHARE,STEAM)

    def test_premier_streaks_include_losses(self):
        games=[(str(i),{'Result':v,'Completed':1}) for i,v in enumerate([1,1,0,1])]
        self.assertEqual(evaluate(2,games),['0','1'])
        self.assertEqual(evaluate(8,games),['0','1','3'])
        self.assertEqual(evaluate(17,games),[])
        self.assertEqual(evaluate(26,[(str(i),{'Result':1}) for i in range(4)]),['0','1','2','3'])

    async def test_sync_cache_and_mode_filter(self):
        def response(req):
            self.assertEqual(req.headers['Authorization'],'Bearer test')
            self.assertEqual(json.loads(req.content)['steam_id'],STEAM)
            return httpx.Response(200,json=details())
        client=httpx.AsyncClient(transport=httpx.MockTransport(response))
        with patch.object(premier.httpx,'AsyncClient',return_value=client),patch.object(premier,'get_next_match_code',AsyncMock(side_effect=[NextMatch(SHARE),NextMatch(None,True)])):
            games=await premier.premier_matches(self.db,self.person,'1970-01-01T00:00:50+00:00',set())
        self.assertEqual(games,[('steam:123',{'Result':1,'Completed':1})])
        self.assertEqual(self.db.execute('select match_cursor from people').fetchone()[0],SHARE)
        self.assertEqual(self.db.execute('select count(*) from valve_matches').fetchone()[0],1)
        self.person['match_cursor']=SHARE
        for mode,expected in [('competitive',[]),('wingman',[]),('premier',[('steam:123',{})])]:
            self.db.execute('update valve_matches set payload=?',(json.dumps(details(mode=mode)),))
            client=httpx.AsyncClient(transport=httpx.MockTransport(response))
            with patch.object(premier.httpx,'AsyncClient',return_value=client),patch.object(premier,'get_next_match_code',AsyncMock(return_value=NextMatch(None,True))):
                self.assertEqual(await premier.premier_matches(self.db,self.person,'1970-01-01T00:00:50+00:00',{'steam:123'}),expected)

    async def test_unresolved_details_do_not_skip_match(self):
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(202,json={})))
        with patch.object(premier.httpx,'AsyncClient',return_value=client),patch.object(premier,'get_next_match_code',AsyncMock(return_value=NextMatch(SHARE))):
            with self.assertRaises(SteamHistoryError):
                await premier.premier_matches(self.db,self.person,'1970-01-01T00:00:50+00:00',set())
        self.assertEqual(self.db.execute('select match_cursor from people').fetchone()[0],'initial')
        self.assertEqual(self.db.execute('select count(*) from valve_matches').fetchone()[0],0)

    async def test_missing_provider_does_not_claim_ready(self):
        with patch.dict(os.environ,CS2_DETAILS_URL='',CS2_DETAILS_TOKEN=''):
            self.assertFalse(premier.premier_configured())
            with self.assertRaises(SteamHistoryError):
                await premier.premier_matches(self.db,self.person,'1970-01-01T00:00:50+00:00',set())
