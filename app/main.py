import asyncio, hashlib, json, os, re, secrets, sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
import httpx
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from app.cs2_history import get_next_match_code, SteamHistoryError
from app.steam_secrets import encrypt_auth_code, normalize_auth_code, normalize_match_code, SecretConfigurationError
from app.faceit_client import verify_account as verify_faceit_account, FaceitError

BASE=Path(__file__).parent
TASKS=json.loads((BASE/'tasks.json').read_text(encoding='utf-8'))
TOKEN=os.getenv('TELEGRAM_BOT_TOKEN','')
ADMIN_CHAT=os.getenv('ADMIN_CHAT_ID','')
ADMIN_USER=os.getenv('ADMIN_USER','admin')
ADMIN_PASSWORD=os.getenv('ADMIN_PASSWORD','')
ADMIN_USERS=json.loads(os.getenv('ADMIN_USERS_JSON','{}'))
DB=os.getenv('DB_PATH','/data/winterpass.db')
PUBLIC_BASE_URL=os.getenv('PUBLIC_BASE_URL','').strip().rstrip('/') or os.getenv('RENDER_EXTERNAL_URL','').strip().rstrip('/')
FACEIT_API_KEY=os.getenv('FACEIT_API_KEY','').strip()
Path(DB).parent.mkdir(parents=True,exist_ok=True)
app=FastAPI(title='Zeus Winter Pass')
basic=HTTPBasic()
poller=None
reminder_task=None

def stamp(): return datetime.now(timezone.utc).isoformat()
def connect():
    c=sqlite3.connect(DB,timeout=25); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c
def setup():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, tg INTEGER UNIQUE NOT NULL, name TEXT NOT NULL,
          phone TEXT, icafe_login TEXT, icafe_member_id TEXT, steam TEXT, steam_id TEXT, steam_auth_encrypted TEXT, match_cursor TEXT,
          faceit TEXT, faceit_id TEXT, faceit_steam_id TEXT, matches INTEGER DEFAULT 0, status TEXT DEFAULT 'draft',
          step TEXT, waiting INTEGER DEFAULT 0, level INTEGER DEFAULT 1, joined TEXT, approved TEXT, finished TEXT, terms_accepted TEXT);
        CREATE TABLE IF NOT EXISTS submissions(id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id),
          level INTEGER NOT NULL, status TEXT DEFAULT 'pending', kind TEXT, file_id TEXT, filename TEXT,
          evidence TEXT, match_ids TEXT DEFAULT '[]', sent TEXT, reviewed TEXT, reviewer TEXT, note TEXT);
        CREATE TABLE IF NOT EXISTS rewards(id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id),
          level INTEGER NOT NULL, amount INTEGER NOT NULL, status TEXT DEFAULT 'pending', due TEXT, paid TEXT, paid_by TEXT,
          UNIQUE(person,level));
        CREATE TABLE IF NOT EXISTS used(person INTEGER NOT NULL REFERENCES people(id), match TEXT NOT NULL,
          submission INTEGER NOT NULL REFERENCES submissions(id), PRIMARY KEY(person,match));
        CREATE TABLE IF NOT EXISTS bot_state(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS steam_connect_tokens(token_hash TEXT PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id),
          created TEXT NOT NULL, expires TEXT NOT NULL, used_at TEXT, steam_id TEXT, openid_nonce TEXT);
        CREATE TABLE IF NOT EXISTS progress(person INTEGER NOT NULL REFERENCES people(id), level INTEGER NOT NULL, at TEXT NOT NULL, PRIMARY KEY(person,level));
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, admin TEXT, action TEXT, person INTEGER,
          submission INTEGER, reward INTEGER, details TEXT, at TEXT);
        CREATE INDEX IF NOT EXISTS submission_queue ON submissions(status,sent);
        """)
        columns={r['name'] for r in c.execute('PRAGMA table_info(people)')}
        for name,kind in [('icafe_login','TEXT'),('icafe_member_id','TEXT'),('steam_id','TEXT'),('steam_auth_encrypted','TEXT'),('match_cursor','TEXT'),('faceit_id','TEXT'),('faceit_steam_id','TEXT'),('terms_accepted','TEXT')]:
            if name not in columns: c.execute('ALTER TABLE people ADD COLUMN '+name+' '+kind)
        c.execute("UPDATE people SET step='icafe' WHERE status='draft' AND icafe_login IS NULL AND step IN ('steam','faceit','matches')")
        c.execute("UPDATE people SET step='faceit',matches=0,faceit_id=NULL,faceit_steam_id=NULL WHERE status='draft' AND icafe_login IS NOT NULL AND step='matches'")
def require_admin(u:HTTPBasicCredentials=Depends(basic)):
    valid = False
    if ADMIN_USERS:
        saved=ADMIN_USERS.get(u.username,'')
        valid=bool(saved) and secrets.compare_digest(u.password,str(saved))
    else:
        valid=bool(ADMIN_PASSWORD and secrets.compare_digest(u.username,ADMIN_USER)
                  and secrets.compare_digest(u.password,ADMIN_PASSWORD))
    if not valid:
        raise HTTPException(401,'Admin login required',headers={'WWW-Authenticate':'Basic'})
    return u.username
def task(n): return TASKS[n-1] if 1<=n<=45 else None
async def telegram(method,data):
    if not TOKEN: return {}
    async with httpx.AsyncClient(timeout=40) as x:
        r=await x.post('https://api.telegram.org/bot'+TOKEN+'/'+method,json=data)
        r.raise_for_status(); return r.json().get('result',{})
async def message(chat,text,**kw):
    if TOKEN and chat:
        try: await telegram('sendMessage',{'chat_id':chat,'text':text,**kw})
        except Exception as e: print('Telegram send error',type(e).__name__)
def valid_url(s,host):
    try:
        p=urlparse(s.strip()); h=(p.hostname or '').lower(); return p.scheme in ('http','https') and (h==host or h.endswith('.'+host))
    except Exception: return False
def canonical_profile(s):
    p=urlparse((s or '').strip())
    host=(p.hostname or '').lower()
    if host.startswith('www.'): host=host[4:]
    return host+(p.path or '').rstrip('/').lower()
def matches_in(s):
    return list(dict.fromkeys(re.findall(r'(?:www\.)?faceit\.com/[^\s]*/room/([a-zA-Z0-9-]+)',s or '',re.I)))

def secure_base_url():
    p=urlparse(PUBLIC_BASE_URL)
    if p.scheme!='https' or not p.netloc or p.path not in ('','/') or p.query or p.fragment:
        raise HTTPException(503,'Xavfsiz ulanish sahifasi uchun HTTPS PUBLIC_BASE_URL sozlanmagan.')
    return PUBLIC_BASE_URL

def issue_connect_token(c,pid):
    raw=secrets.token_urlsafe(32)
    now=datetime.now(timezone.utc)
    c.execute('DELETE FROM steam_connect_tokens WHERE expires<=?',(now.isoformat(),))
    c.execute('INSERT INTO steam_connect_tokens(token_hash,person,created,expires) VALUES(?,?,?,?)',
      (hashlib.sha256(raw.encode()).hexdigest(),pid,now.isoformat(),(now+timedelta(minutes=20)).isoformat()))
    return raw

def find_connect_token(c,raw):
    if not raw:return None
    row=c.execute('SELECT * FROM steam_connect_tokens WHERE token_hash=?',(hashlib.sha256(raw.encode()).hexdigest(),)).fetchone()
    if not row or row['used_at'] or row['expires']<=stamp():return None
    return row

def connect_row_from_cookie(request,c):
    return find_connect_token(c,request.cookies.get('zeus_connect',''))

async def update(u):
    m=u.get('message')
    if not m: return
    if m.get('chat',{}).get('type')!='private': return
    chat=m['chat']['id']; user=m['from']; tg=user['id']; text=(m.get('text') or m.get('caption') or '').strip()
    cmd=text.split()[0].lower().split('@')[0] if text.startswith('/') else ''
    with connect() as c:
        p=c.execute('SELECT * FROM people WHERE tg=?',(tg,)).fetchone()
        if cmd in ('/start','/register') or not p:
            if p and p['status']!='draft':
                await message(chat,'Siz ro‘yxatdan o‘tgansiz. Buyruqlar: /task, /submit, /status, /leaderboard, /connectsteam.')
                return
            if p and p['status']=='draft':
                prompts={'consent':'Ro‘yxatdan o‘tishdan oldin qoidalarni ko‘rib, /agree buyrug‘i bilan rozilik bering.','icafe':'iCafe loginini yuboring.','faceit':'FACEIT profil havolasini yuboring.','steam_auth':'Steam ulashni davom ettirish uchun /connectsteam yuboring.'}
                prompt=prompts.get(p['step'],'Ro‘yxatdan o‘tish davom etmoqda. Oxirgi so‘ralgan ma’lumotni yuboring.')
                await message(chat,prompt,reply_markup=({'keyboard':[[{'text':'📱 Telefon raqamimni yuborish','request_contact':True}]],'resize_keyboard':True,'one_time_keyboard':True} if p['step']=='phone' else {'remove_keyboard':True}))
                return
            c.execute("INSERT INTO people(tg,name,status,step,joined) VALUES(?,?,'draft','consent',?)",(tg,user.get('first_name','Gamer'),stamp()))
            await message(chat,'⚡ ZEUS WINTER PASS — ro‘yxatdan o‘tish qoidalari\n\nSteam, FACEIT va iCafe akkauntlaringizni ulaganingizdan so‘ng ularni mavsum davomida o‘zgartirib bo‘lmaydi. Bir ishtirokchi — bitta Telegram, Steam, FACEIT va iCafe akkaunti. Ma’lumotlarni to‘g‘ri kiriting.\n\nVazifa dalilini bot orqali yuborasiz; tekshiruv natijasi botda ko‘rsatiladi. Tasdiqlangan bonus iCafe loginiga 24 soat ichida qo‘lda o‘tkaziladi. iCafe API yoki klub sessiyasini tekshirish ishlatilmaydi.\n\nQoidalar va ma’lumotlaringizni qayta ishlashga rozilik bersangiz /agree yuboring. Rozilik bermasangiz ro‘yxatdan o‘tish davom etmaydi.')
            return
        p=c.execute('SELECT * FROM people WHERE tg=?',(tg,)).fetchone()
        if cmd=='/agree':
            if p and p['status']=='draft' and p['step']=='consent':
                c.execute("UPDATE people SET terms_accepted=?,step='phone' WHERE id=?",(stamp(),p['id']))
                await message(chat,'Roziligingiz saqlandi. Telefon raqamingizni tugma orqali yuboring.',reply_markup={'keyboard':[[{'text':'📱 Telefon raqamimni yuborish','request_contact':True}]],'resize_keyboard':True,'one_time_keyboard':True})
            else:
                await message(chat,'Avval /start orqali ro‘yxatdan o‘tishni boshlang.')
            return
        if p and p['status']=='draft' and p['step']=='consent':
            await message(chat,'Avval qoidalarni o‘qing va rozilik uchun /agree yuboring.')
            return
        if cmd=='/disconnectsteam':
            await message(chat,'Passga bog‘langan Steam va FACEIT akkauntlarini uzib yoki almashtirib bo‘lmaydi. Steam kodini yangilash uchun /connectsteam yuboring; faqat shu Steam akkaunti qabul qilinadi.'); return
        if cmd=='/connectsteam':
            allowed=(p['status']=='draft' and p['step']=='steam_auth') or p['status']=='pending' or (p['status'] in ('active','completed') and bool(p['steam_id']))
            if not allowed:
                await message(chat,'Pass boshlangan akkauntni ulash uchun admin bilan bog‘laning.'); return
            try: base=secure_base_url()
            except HTTPException:
                await message(chat,'Xavfsiz ulanish sahifasi hozircha sozlanmagan.'); return
            link=base+'/connect#'+issue_connect_token(c,p['id'])
            note='Steam ulanish havolasi 20 daqiqa amal qiladi. Steam parolingizni kiritmang.'
            if p['steam_id']: note+=' Akkauntni almashtirish bloklangan; bu havola faqat shu Steam akkauntining kodini yangilaydi.'
            await message(chat,note)
            await message(chat,link); return
        if p['status']=='draft':
            step=p['step']
            if step=='phone':
                contact=m.get('contact',{})
                if not contact.get('phone_number') or contact.get('user_id')!=tg:
                    await message(chat,'O‘zingizning raqamingizni telefon tugmasi orqali yuboring.'); return
                c.execute("UPDATE people SET phone=?,step='icafe' WHERE id=?",(contact['phone_number'],p['id']))
                await message(chat,'iCafe akkauntingizdagi loginni yuboring.',reply_markup={'remove_keyboard':True})
            elif step=='icafe':
                if not re.fullmatch(r'[A-Za-z0-9_.@-]{2,64}',text):
                    await message(chat,'iCafe login noto‘g‘ri ko‘rinishda. Loginni qayta yuboring.'); return
                other=c.execute("SELECT 1 FROM people WHERE id<>? AND icafe_login=? COLLATE NOCASE AND status IN ('draft','pending','active','completed')",(p['id'],text)).fetchone()
                if other:
                    await message(chat,'Bu iCafe logini boshqa ishtirokchiga bog‘langan. To‘g‘ri login bilan qayta urinib ko‘ring.'); return
                c.execute("UPDATE people SET icafe_login=?,step='faceit' WHERE id=? AND icafe_login IS NULL",(text,p['id']))
                await message(chat,'iCafe logini saqlandi. Uni mavsum davomida almashtirib bo‘lmaydi. Endi FACEIT profil havolasini yuboring.')
            elif step=='faceit':
                if not valid_url(text,'faceit.com'):
                    await message(chat,'FACEIT profil havolasi noto‘g‘ri.'); return
                try:
                    base=secure_base_url()
                    verified=await verify_faceit_account(text,steam_id='',api_key=FACEIT_API_KEY)
                except HTTPException:
                    await message(chat,'Xavfsiz Steam ulanish sahifasi hozircha sozlanmagan. Admin PUBLIC_BASE_URL ni HTTPS bilan sozlashi kerak.'); return
                except FaceitError as exc:
                    await message(chat,str(exc)); return
                candidate=canonical_profile(text)
                others=c.execute("SELECT id,faceit,faceit_id FROM people WHERE id<>? AND status IN ('draft','pending','active','completed')",(p['id'],)).fetchall()
                if any((r['faceit_id'] and r['faceit_id']==verified.player_id) or (r['faceit'] and canonical_profile(r['faceit'])==candidate) for r in others):
                    await message(chat,'Bu FACEIT akkaunti boshqa ishtirokchiga bog‘langan. Admin bilan bog‘laning.'); return
                c.execute("UPDATE people SET faceit=?,faceit_id=?,faceit_steam_id=?,matches=?,step='steam_auth' WHERE id=?",
                    (text.strip().rstrip('/'),verified.player_id,verified.steam_id,verified.verified_matches,p['id']))
                link=base+'/connect#'+issue_connect_token(c,p['id'])
                await message(chat,'FACEIT profilingiz va kamida 100 ta CS2 match API orqali tekshirildi. Endi aynan shu FACEIT profiliga bog‘langan Steam akkauntni tasdiqlang. Parolingizni botga yubormang.')
                await message(chat,link)
            return
        if cmd in ('/task','/level'):
            if p['status']!='active': await message(chat,'Arizangiz hali tasdiqlanmagan.'); return
            t=task(p['level'])
            await message(chat,('Pass yakunlandi. Tabriklaymiz!' if not t else str(t['level'])+'-daraja ('+t['stage']+')\n'+t['task']+'\nDalil yuborish: /submit'))
            return
        if cmd=='/submit':
            if p['status']!='active' or not task(p['level']): await message(chat,'Hozir topshiriq yubora olmaysiz.'); return
            c.execute('UPDATE people SET waiting=1 WHERE id=?',(p['id'],))
            await message(chat,'Joriy daraja dalilini rasm, hujjat, video yoki havola ko‘rinishida yuboring. FACEIT match havolalarini matnda qo‘shing.')
            return
        if cmd=='/status':
            done=max(0,min(45,p['level']-1))
            await message(chat,'Holat: '+p['status']+' · Daraja: '+str(done)+'/45'+(' · Joriy: '+str(p['level']) if p['level']<=45 else ' · Pass yakunlandi'))
            return
        if cmd=='/leaderboard':
            rows=c.execute("SELECT name,MIN(45,level-1) done FROM people WHERE status IN ('active','completed') ORDER BY done DESC,COALESCE((SELECT at FROM progress WHERE person=people.id AND level=MIN(45,people.level-1)),approved),id LIMIT 20").fetchall()
            await message(chat,'🏆 Leaderboard\n'+('\n'.join(str(i)+'. '+r['name']+' — '+str(r['done'])+'/45' for i,r in enumerate(rows,1)) if rows else 'Hali ishtirokchi yo‘q.')); return
        if p['status']!='active' or not p['waiting']:
            await message(chat,'Buyruqlar: /task, /submit, /status, /leaderboard, /connectsteam'); return
        fid=None; filename=None; kind='text'
        if m.get('photo'): kind='photo'; fid=m['photo'][-1]['file_id']
        elif m.get('document'): kind='document'; fid=m['document']['file_id']; filename=m['document'].get('file_name')
        elif m.get('video'): kind='video'; fid=m['video']['file_id']
        elif not text: await message(chat,'Rasm, hujjat, video yoki havola yuboring.'); return
        mids=matches_in(text)
        if any(c.execute('SELECT 1 FROM used WHERE person=? AND match=?',(p['id'],mid)).fetchone() for mid in mids):
            await message(chat,'Bu match avval topshirilgan. Boshqa match yuboring.'); return
        cur=c.execute('INSERT INTO submissions(person,level,kind,file_id,filename,evidence,match_ids,sent) VALUES(?,?,?,?,?,?,?,?)',
            (p['id'],p['level'],kind,fid,filename,text,json.dumps(mids),stamp()))
        for mid in mids: c.execute('INSERT INTO used VALUES(?,?,?)',(p['id'],mid,cur.lastrowid))
        c.execute('UPDATE people SET waiting=0 WHERE id=?',(p['id'],))
        await message(chat,'Dalilingiz adminga yuborildi. Tekshiruv natijasini kuting.')
        await message(ADMIN_CHAT,'Yangi dalil #'+str(cur.lastrowid)+' · '+p['name']+' · '+str(p['level'])+'-daraja. Paneldan tekshiring.')

async def poll():
    with connect() as c:
        row=c.execute("SELECT value FROM bot_state WHERE key='update_offset'").fetchone()
    offset=int(row['value']) if row else 0
    async with httpx.AsyncClient(timeout=40) as x:
        while True:
            try:
                r=await x.get('https://api.telegram.org/bot'+TOKEN+'/getUpdates',params={'offset':offset,'timeout':25,'allowed_updates':'["message"]'})
                r.raise_for_status()
                for u in r.json().get('result',[]):
                    offset=max(offset,u['update_id']+1)
                    with connect() as c:
                        c.execute("INSERT OR REPLACE INTO bot_state(key,value) VALUES('update_offset',?)",(str(offset),))
                    try: await update(u)
                    except Exception as e: print('Update processing error',type(e).__name__,str(e)[:180])
            except asyncio.CancelledError: raise
            except Exception as e: print('Telegram polling error',type(e).__name__); await asyncio.sleep(5)
async def reminders():
    while True:
        try:
            now=datetime.now(ZoneInfo('Asia/Tashkent'))
            local_day=now.date().isoformat()
            with connect() as c:
                last=c.execute("SELECT value FROM bot_state WHERE key='daily_reward_report_date'").fetchone()
                rows=c.execute("SELECT r.id,r.level,r.amount,r.status,r.due,p.name,p.icafe_login,p.tg FROM rewards r JOIN people p ON p.id=r.person WHERE r.status IN ('pending','overdue') ORDER BY r.due,r.id").fetchall()
                for r in rows:
                    if r['status']=='pending' and r['due'] and r['due']<=stamp():
                        c.execute("UPDATE rewards SET status='overdue' WHERE id=?",(r['id'],))
                if now.hour>=4 and (not last or last['value']!=local_day) and ADMIN_CHAT:
                    if rows:
                        lines=['⚡ ZEUS WINTER PASS','💸 BONUSLARNI QO‘LDA HISOBGA O‘TKAZISH','Sana: '+now.strftime('%d.%m.%Y'),'']
                        total=0
                        for i,r in enumerate(rows,1):
                            total+=r['amount']
                            lines.extend([f"{i}) 👤 {r['name']}",f"   iCafe login: {r['icafe_login'] or 'ko‘rsatilmagan'}",f"   🎯 {r['level']}-daraja · 💰 {format(r['amount'], ',').replace(',', ' ')} so‘m",f"   🆔 Reward #{r['id']} · Telegram ID {r['tg']}",''])
                        lines.append('Jami: '+format(total,',').replace(',',' ')+' so‘m · '+str(len(rows))+' ta bonus')
                    else:
                        lines=['⚡ ZEUS WINTER PASS','✅ Bugun kutilayotgan bonus yo‘q.','Sana: '+now.strftime('%d.%m.%Y')]
                    report='\n'.join(lines)
                    chunks=[]; current=''
                    for line in report.splitlines():
                        if len(current)+len(line)+1>3500:
                            chunks.append(current); current=''
                        current+=( '\n' if current else '')+line
                    if current: chunks.append(current)
                    for chunk in chunks: await telegram('sendMessage',{'chat_id':ADMIN_CHAT,'text':chunk})
                    c.execute("INSERT OR REPLACE INTO bot_state(key,value) VALUES('daily_reward_report_date',?)",(local_day,))
            await asyncio.sleep(60)
        except asyncio.CancelledError: raise
        except Exception as e:
            print('Daily reward report error',type(e).__name__,str(e)[:180])
            await asyncio.sleep(60)

PAGE="""<!doctype html><html lang='uz'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Zeus Winter Pass</title><style>
body{margin:0;background:#10141c;color:#edf1f7;font:15px system-ui}header,main{max-width:1200px;margin:auto;padding:20px}header{border-bottom:1px solid #30394a}h1{color:#e8b64c}nav{display:flex;gap:8px;flex-wrap:wrap}button{background:#263142;border:1px solid #40506a;color:white;padding:10px;border-radius:8px;cursor:pointer;margin:3px}.ok{background:#176047}.bad{background:#71323a}article,.metric{background:#1a2230;border:1px solid #30394a;border-radius:12px;padding:16px;margin:12px 0}.cards{display:flex;gap:12px;flex-wrap:wrap}.metric{min-width:130px}small{color:#a7b2c2}a{color:#82c8ff}table{width:100%;background:#1a2230}td,th{padding:9px;text-align:left;border-bottom:1px solid #30394a}#out{margin-top:20px}
</style><header><h1>⚡ Zeus Winter Pass</h1><small>Admin panel · 2026/27</small></header><main><div id='metrics' class='cards'></div><nav><button data-tab='queue'>Dalillar</button><button data-tab='registrations'>Arizalar</button><button data-tab='rewards'>Bonuslar</button><button data-tab='participants'>Ishtirokchilar</button><button data-tab='leaderboard'>Leaderboard</button><button data-tab='audit'>Tarix</button></nav><div id='out'></div></main><script>
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
async function api(path,options){var r=await fetch('/api/admin/'+path,Object.assign({headers:{'Content-Type':'application/json'}},options||{}));var j=await r.json();if(!r.ok)throw Error(j.detail||'Xatolik');return j}
async function load(tab){try{var m=await api('overview');document.getElementById('metrics').innerHTML=[['Ishtirokchi',m.participants],['Tekshiruv',m.pending],['Bonus kutilmoqda',m.rewards],['Muddati o‘tgan',m.overdue]].map(function(x){return '<div class=metric><small>'+x[0]+'</small><h2>'+x[1]+'</h2></div>'}).join('');tab=tab||'queue';var rows=await api(tab);var o=document.getElementById('out');o.dataset.tab=tab;
if(tab==='queue')o.innerHTML='<h2>Dalillarni tekshirish</h2>'+rows.map(function(x){return '<article><b>#'+x.id+' · '+esc(x.name)+' · '+x.level+'-daraja</b><p>'+esc(x.task)+'</p><small>'+esc(x.phone)+' · iCafe: '+esc(x.icafe_login)+' · '+esc(x.sent)+' · <a target=_blank href="'+esc(x.faceit)+'">FACEIT</a></small><p>'+esc(x.evidence||x.filename||x.kind)+' '+(x.file_id?'<a target=_blank href="/api/admin/submissions/'+x.id+'/file">Faylni ko‘rish</a>':'')+'</p><button class=ok data-review="approved" data-id="'+x.id+'">Tasdiqlash</button><button class=bad data-review="rejected" data-id="'+x.id+'">Rad etish</button><button data-review="needs_more_evidence" data-id="'+x.id+'">Qayta so‘rash</button></article>'}).join('')||'<p>Tekshiruv kutilmayapti.</p>';
else if(tab==='registrations')o.innerHTML='<h2>Yangi arizalar</h2>'+rows.map(function(x){return '<article><b>'+esc(x.name)+'</b><p>'+esc(x.phone)+' · iCafe: '+esc(x.icafe_login)+' · FACEIT matchlari: '+x.matches+' (API orqali tasdiqlangan)'+'</p><p><a target=_blank href="'+esc(x.steam)+'">Steam</a> · <a target=_blank href="'+esc(x.faceit)+'">FACEIT</a></p><button class=ok data-reg="approve" data-id="'+x.id+'">Tasdiqlash</button><button class=bad data-reg="reject" data-id="'+x.id+'">Rad etish</button></article>'}).join('')||'<p>Ariza yo‘q.</p>';
else if(tab==='rewards')o.innerHTML='<h2>Bonuslar</h2>'+rows.map(function(x){return '<article><b>'+esc(x.name)+' · '+x.level+'-daraja · '+Number(x.amount).toLocaleString()+' so‘m</b><p>'+esc(x.phone)+' · iCafe: '+esc(x.icafe_login)+' · '+esc(x.status)+' · muddati: '+esc(x.due)+'</p>'+(x.status!=='paid'?'<button class=ok data-paid="'+x.id+'">Balansga o‘tkazildi</button>':'To‘langan: '+esc(x.paid))+'</article>'}).join('')||'<p>Bonus yo‘q.</p>';
else if(tab==='participants')o.innerHTML='<h2>Ishtirokchilar</h2><table><tr><th>Nick</th><th>Holat</th><th>Yopilgan</th><th>Telefon</th><th>iCafe login</th><th>FACEIT</th></tr>'+rows.map(function(x){return '<tr><td>'+esc(x.name)+'</td><td>'+esc(x.status)+'</td><td>'+Math.min(45,x.level-1)+'/45</td><td>'+esc(x.phone)+'</td><td>'+esc(x.icafe_login)+'</td><td><a href="'+esc(x.faceit)+'">Profil</a></td></tr>'}).join('')+'</table>';
else if(tab==='leaderboard')o.innerHTML='<h2>Leaderboard</h2><table><tr><th>#</th><th>Ishtirokchi</th><th>Daraja</th><th>Holat</th></tr>'+rows.map(function(x,i){return '<tr><td>'+ (i+1)+'</td><td>'+esc(x.name)+'</td><td>'+x.level+'/45</td><td>'+esc(x.status)+'</td></tr>'}).join('')+'</table>';
else o.innerHTML='<h2>Admin harakatlari</h2><table><tr><th>Vaqt</th><th>Admin</th><th>Amal</th><th>Ishtirokchi</th><th>Tafsilot</th></tr>'+rows.map(function(x){return '<tr><td>'+esc(x.at)+'</td><td>'+esc(x.admin)+'</td><td>'+esc(x.action)+'</td><td>'+esc(x.person)+'</td><td>'+esc(x.details)+'</td></tr>'}).join('')+'</table>'
}catch(e){document.getElementById('out').innerHTML='<article>'+esc(e.message)+'</article>'}}
document.querySelector('nav').addEventListener('click',function(e){if(e.target.dataset.tab)load(e.target.dataset.tab)});
document.getElementById('out').addEventListener('click',async function(e){var b=e.target,d=b.dataset;try{
if(d.review){var reason=d.review==='approved'?'':prompt('Rad etish yoki qayta yuborish izohi:');if(reason===null)return;if(d.review!=='approved'&&!reason.trim())return;await api('submissions/'+d.id+'/review',{method:'POST',body:JSON.stringify({status:d.review,reason:reason})})}
if(d.reg){var reason=d.reg==='reject'?prompt('Rad etish sababi:'):'';if(reason===null)return;if(d.reg==='reject'&&!reason.trim())return;await api('participants/'+d.id+'/'+d.reg,{method:'POST',body:JSON.stringify({reason:reason})})}
if(d.paid){if(!confirm('iCafe balansiga bonus kiritilganini tasdiqlaysizmi?'))return;await api('rewards/'+d.paid+'/paid',{method:'POST',body:'{}'})}
if(d.review||d.reg||d.paid)load(document.getElementById('out').dataset.tab)
}catch(err){alert(err.message)}});load('queue');setInterval(function(){load(document.getElementById('out').dataset.tab)},60000);
</script></html>"""
@app.on_event('startup')
async def initialize():
    global poller, reminder_task
    setup()
    reminder_task=asyncio.create_task(reminders())
    if TOKEN:
        try:
            await telegram('deleteWebhook',{'drop_pending_updates':False})
            await telegram('setMyCommands',{'commands':[{'command':'agree','description':'Qoidalarga rozilik berish'},{'command':'task','description':'Joriy daraja vazifasi'},{'command':'submit','description':'Vazifa dalilini yuborish'},{'command':'status','description':'Pass holatim'},{'command':'leaderboard','description':'Ishtirokchilar reytingi'},{'command':'connectsteam','description':'Shu Steam akkauntining kodini yangilash'}]})
        except Exception as e: print('Telegram initialization error',type(e).__name__)
    poller=asyncio.create_task(poll()) if TOKEN else None
@app.on_event('shutdown')
async def close():
    tasks=[t for t in (poller,reminder_task) if t]
    for t in tasks: t.cancel()
    if tasks: await asyncio.gather(*tasks,return_exceptions=True)
CONNECT_PAGE="""<!doctype html><html lang="uz"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>Steam ulanishi · Zeus Winter Pass</title><style>body{font:16px system-ui;background:#10141c;color:#edf1f7;max-width:620px;margin:40px auto;padding:0 18px}main{background:#1a2230;border:1px solid #30394a;border-radius:14px;padding:22px}h1{color:#e8b64c}button{background:#d6a840;color:#111;border:0;border-radius:8px;padding:12px 16px;font-weight:700;cursor:pointer}input{box-sizing:border-box;width:100%;margin:8px 0 16px;padding:12px;border-radius:8px;border:1px solid #536177;background:#111722;color:white}small{color:#b9c3d1}.hidden{display:none}.error{color:#ff9e9e}</style><main><h1>⚡ Steam ulanishi</h1><p id="status">Xavfsiz ulanish tekshirilmoqda…</p><section id="steam" class="hidden"><p>Steam akkauntingiz egasi ekaningizni tasdiqlash uchun Steam’ga kiring. Biz Steam parolingizni ko‘rmaymiz.</p><form action="/connect/steam-login" method="post"><button>Steam orqali tasdiqlash</button></form></section><form id="codes" class="hidden"><label>Game Authentication Code</label><input name="auth_code" autocomplete="off" required placeholder="XXXX-XXXX-XXXX"><small>Bu kod match tarixini o‘qishga ruxsat beradi. Uni bot chatiga yubormang.</small><p><label>Eng so‘nggi match-sharing kodi</label><input name="match_code" autocomplete="off" required placeholder="CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"><small>Steam’dagi “Your most recently completed match token” maydonidan oling.</small></p><button type="submit">Xavfsiz saqlash va tekshirish</button></form></main><script>const statusEl=document.getElementById('status');async function refresh(){try{const r=await fetch('/api/connect/status',{credentials:'same-origin'});if(!r.ok)throw Error('Havola yaroqsiz yoki muddati tugagan. Botda /connectsteam yuborib yangisini oling.');const j=await r.json();document.getElementById('steam').classList.toggle('hidden',j.steam_verified);document.getElementById('codes').classList.toggle('hidden',!j.steam_verified);statusEl.textContent=j.steam_verified?'Steam akkauntingiz tasdiqlandi. Endi ikkala kodni kiriting.':'Avval Steam akkauntingizni tasdiqlang.'}catch(e){statusEl.textContent=e.message;statusEl.className='error'}}async function start(){let token=location.hash.slice(1);if(token){history.replaceState(null,'',location.pathname);try{const r=await fetch('/api/connect/session',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({token})});token='';if(!r.ok)throw Error('Havola yaroqsiz yoki muddati tugagan.')}catch(e){statusEl.textContent=e.message;statusEl.className='error';return}}await refresh()}document.getElementById('codes').addEventListener('submit',async e=>{e.preventDefault();const f=new FormData(e.target);statusEl.textContent='Tekshirilmoqda…';try{const r=await fetch('/api/connect/steam',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({auth_code:f.get('auth_code'),match_code:f.get('match_code')})});const j=await r.json();if(!r.ok)throw Error(j.detail||'Ulanishda xatolik');document.getElementById('codes').classList.add('hidden');document.getElementById('steam').classList.add('hidden');statusEl.textContent='Steam match-history ulanishi saqlandi. Botga qayting.'}catch(err){statusEl.textContent=err.message;statusEl.className='error'}});start();</script></html>"""

@app.get('/connect',response_class=HTMLResponse)
def connect_page():
    response=HTMLResponse(CONNECT_PAGE)
    response.headers['Cache-Control']='no-store'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Content-Security-Policy']="default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    return response

def require_connect_origin(request):
    origin=request.headers.get('origin','').rstrip('/')
    if origin!=secure_base_url():
        raise HTTPException(403,'So‘rov manbasi rad etildi.')

@app.post('/api/connect/session')
async def connect_session(request:Request):
    require_connect_origin(request)
    try: data=await request.json(); raw=str(data.get('token',''))
    except Exception: raise HTTPException(400,'Ulanish havolasi noto‘g‘ri.')
    with connect() as c:
        row=find_connect_token(c,raw)
        if not row: raise HTTPException(410,'Ulanish havolasi yaroqsiz yoki muddati tugagan.')
    response=Response(content='{"ok":true}',media_type='application/json')
    response.set_cookie('zeus_connect',raw,max_age=1200,httponly=True,secure=True,samesite='lax',path='/')
    response.headers['Cache-Control']='no-store'
    return response

@app.get('/api/connect/status')
def connect_status(request:Request):
    with connect() as c:
        row=connect_row_from_cookie(request,c)
        if not row: raise HTTPException(401,'Ulanish havolasi yaroqsiz yoki muddati tugagan.')
        return {'valid':True,'steam_verified':bool(row['steam_id'])}

@app.post('/connect/steam-login')
def steam_login(request:Request):
    require_connect_origin(request)
    with connect() as c:
        row=connect_row_from_cookie(request,c)
        if not row: raise HTTPException(401,'Ulanish havolasi yaroqsiz yoki muddati tugagan.')
        nonce=secrets.token_urlsafe(24)
        c.execute('UPDATE steam_connect_tokens SET openid_nonce=? WHERE token_hash=?',(nonce,row['token_hash']))
    base=secure_base_url()
    return_to=base+'/connect/steam-callback?nonce='+nonce
    params={'openid.ns':'http://specs.openid.net/auth/2.0','openid.mode':'checkid_setup',
      'openid.return_to':return_to,'openid.realm':base+'/',
      'openid.identity':'http://specs.openid.net/auth/2.0/identifier_select',
      'openid.claimed_id':'http://specs.openid.net/auth/2.0/identifier_select'}
    return RedirectResponse('https://steamcommunity.com/openid/login?'+urlencode(params),status_code=303)

@app.get('/connect/steam-callback')
async def steam_callback(request:Request,nonce:str=''):
    with connect() as c:
        row=connect_row_from_cookie(request,c)
        if not row or not nonce or not secrets.compare_digest(row['openid_nonce'] or '',nonce):
            raise HTTPException(400,'Steam tasdiqlash muddati o‘tgan. Botdan yangi havola oling.')
    fields={k:v for k,v in request.query_params.items() if k.startswith('openid.')}
    claimed=fields.get('openid.claimed_id','')
    identity=fields.get('openid.identity','')
    match=re.fullmatch(r'https://steamcommunity\.com/openid/id/(7656119[0-9]{10})',claimed)
    expected_return=secure_base_url()+'/connect/steam-callback?nonce='+nonce
    if (fields.get('openid.op_endpoint')!='https://steamcommunity.com/openid/login'
        or fields.get('openid.return_to')!=expected_return
        or fields.get('openid.mode')!='id_res'
        or fields.get('openid.ns')!='http://specs.openid.net/auth/2.0'
        or not match or identity!=claimed):
        raise HTTPException(400,'Steam tasdiqlash javobi tekshiruvdan o‘tmadi.')
    steam_id=match.group(1)
    verify=dict(fields); verify['openid.mode']='check_authentication'
    try:
        async with httpx.AsyncClient(timeout=15) as x:
            response=await x.post('https://steamcommunity.com/openid/login',data=verify)
        valid=response.status_code==200 and re.search(r'(?m)^is_valid:true\s*$',response.text) is not None
    except httpx.HTTPError:
        valid=False
    if not valid: raise HTTPException(400,'Steam akkauntini tasdiqlab bo‘lmadi. Qayta urinib ko‘ring.')
    with connect() as c:
        row=connect_row_from_cookie(request,c)
        if not row or not secrets.compare_digest(row['openid_nonce'] or '',nonce):
            raise HTTPException(410,'Ulanish havolasi yaroqsiz yoki muddati tugagan.')
        person=c.execute('SELECT steam_id,status FROM people WHERE id=?',(row['person'],)).fetchone()
        if not person: raise HTTPException(404,'Ishtirokchi topilmadi.')
        if person['steam_id'] and person['steam_id']!=steam_id:
            raise HTTPException(409,'Passga ulangan Steam akkauntni almashtirib bo‘lmaydi.')
        if person['status'] in ('active','completed') and not person['steam_id']:
            raise HTTPException(409,'Pass boshlangan akkauntga yangi Steam profil ulab bo‘lmaydi.')
        owner=c.execute("SELECT id FROM people WHERE steam_id=? AND id<>? AND status IN ('draft','pending','active','completed')",(steam_id,row['person'])).fetchone()
        if owner: raise HTTPException(409,'Bu Steam akkaunti boshqa passga bog‘langan.')
        c.execute('UPDATE steam_connect_tokens SET steam_id=?,openid_nonce=NULL WHERE token_hash=?',(steam_id,row['token_hash']))
    return RedirectResponse('/connect?steam=1',status_code=303)

@app.post('/api/connect/steam')
async def save_steam_connection(request:Request):
    require_connect_origin(request)
    try: data=await request.json()
    except Exception: raise HTTPException(400,'Kiritilgan ma’lumot noto‘g‘ri.')
    try:
        auth=normalize_auth_code(str(data.get('auth_code','')))
        match_code=normalize_match_code(str(data.get('match_code','')))
        encrypted=encrypt_auth_code(auth)
    except ValueError as exc:
        raise HTTPException(400,str(exc))
    except SecretConfigurationError:
        raise HTTPException(503,'Serverda maxfiy kodni shifrlash sozlanmagan.')
    with connect() as c:
        row=connect_row_from_cookie(request,c)
        if not row: raise HTTPException(410,'Ulanish havolasi yaroqsiz yoki muddati tugagan.')
        if not row['steam_id']: raise HTTPException(400,'Avval Steam akkauntingizni tasdiqlang.')
        person=c.execute('SELECT * FROM people WHERE id=?',(row['person'],)).fetchone()
        if not person: raise HTTPException(404,'Ishtirokchi topilmadi.')
        if person['steam_id'] and person['steam_id']!=row['steam_id']:
            raise HTTPException(409,'Passga ulangan Steam akkauntni almashtirib bo‘lmaydi.')
        if person['step']=='steam_auth' and (not person['faceit_id'] or person['faceit_steam_id']!=row['steam_id']):
            raise HTTPException(409,'FACEIT yoki Steam akkaunti mosligi tekshiruvi to‘liq yakunlanmagan.')
        if person['status'] in ('active','completed') and not person['steam_id']:
            raise HTTPException(409,'Pass boshlangan; Steam akkauntni keyin ulab bo‘lmaydi. Admin bilan bog‘laning.')
        if person['faceit_steam_id'] and person['faceit_steam_id']!=row['steam_id']:
            raise HTTPException(409,'Steam akkaunti FACEIT profiliga mos emas; boshqa akkauntni ulab bo‘lmaydi.')
        owner=c.execute("SELECT id FROM people WHERE steam_id=? AND id<>? AND status IN ('draft','pending','active','completed')",(row['steam_id'],person['id'])).fetchone()
        if owner: raise HTTPException(409,'Bu Steam akkaunti boshqa passga bog‘langan.')
        try:
            await get_next_match_code(row['steam_id'],auth,match_code)
        except SteamHistoryError as exc:
            raise HTTPException(400,str(exc))
        c.execute("""UPDATE people SET steam=?,steam_id=?,steam_auth_encrypted=?,
          match_cursor=CASE WHEN steam_id IS NULL THEN ? ELSE match_cursor END,
          status=CASE WHEN step='steam_auth' THEN 'active' ELSE status END,
          approved=CASE WHEN step='steam_auth' THEN ? ELSE approved END,
          step=CASE WHEN step='steam_auth' THEN NULL ELSE step END WHERE id=?""",
          ('https://steamcommunity.com/profiles/'+row['steam_id'],row['steam_id'],encrypted,match_code,stamp(),person['id']))
        c.execute('UPDATE steam_connect_tokens SET used_at=? WHERE token_hash=?',(stamp(),row['token_hash']))
        tg=person['tg']; was_registration=person['step']=='steam_auth'
    await message(tg,'Steam match-history ulanishi muvaffaqiyatli saqlandi.'+(' Ro‘yxatdan o‘tish avtomatik tasdiqlandi. /task bilan 1-levelni boshlang.' if was_registration else ''))
    response=Response(content='{"ok":true}',media_type='application/json')
    response.delete_cookie('zeus_connect',path='/',secure=True,httponly=True,samesite='lax')
    response.headers['Cache-Control']='no-store'
    return response

@app.get('/admin',response_class=HTMLResponse)
def panel(user=Depends(require_admin)): return HTMLResponse(PAGE)
@app.get('/health')
def health():
    try:
        secure_base_url(); secure_url=True
    except HTTPException:
        secure_url=False
    try:
        encrypt_auth_code('0000-0000-0000'); encryption_ready=True
    except SecretConfigurationError:
        encryption_ready=False
    faceit_ready=bool(FACEIT_API_KEY)
    registration_ready=bool(TOKEN and faceit_ready and encryption_ready and secure_url)
    return {
        'ok':True,
        'registration_ready':registration_ready,
        'full_automation_ready':False,
        'telegram_configured':bool(TOKEN),
        'faceit_api_configured':faceit_ready,
        'icafe_api_required':False,
        'icafe_login_collection':True,
        'reward_report_chat_configured':bool(ADMIN_CHAT),
        'steam_encryption_configured':encryption_ready,
        'steam_connection_url_configured':secure_url,
        'level_automatic_verification':False,
        'manual_reward_payout':True
    }
@app.get('/')
def home(): return RedirectResponse('/admin')
@app.get('/api/admin/overview')
def overview(user=Depends(require_admin)):
    with connect() as c:
        return {'participants':c.execute("SELECT COUNT(*) FROM people WHERE status IN ('active','completed')").fetchone()[0],
                'pending':c.execute("SELECT COUNT(*) FROM submissions WHERE status='pending'").fetchone()[0],
                'rewards':c.execute("SELECT COUNT(*) FROM rewards WHERE status='pending'").fetchone()[0],
                'overdue':c.execute("SELECT COUNT(*) FROM rewards WHERE status='overdue'").fetchone()[0]}
@app.get('/api/admin/queue')
def queue(user=Depends(require_admin)):
    with connect() as c:
        return [{**dict(r),'task':task(r['level'])['task']} for r in c.execute("SELECT s.*,p.name,p.phone,p.icafe_login,p.steam,p.steam_id,p.faceit FROM submissions s JOIN people p ON p.id=s.person WHERE s.status='pending' ORDER BY s.sent")]
@app.get('/api/admin/registrations')
def registrations(user=Depends(require_admin)):
    with connect() as c:return [dict(x) for x in c.execute("SELECT id,tg,name,phone,icafe_login,steam,steam_id,faceit,faceit_id,matches,status,level,joined FROM people WHERE status='pending' ORDER BY joined")]
@app.get('/api/admin/participants')
def participants(user=Depends(require_admin)):
    with connect() as c:return [dict(x) for x in c.execute("SELECT id,tg,name,phone,icafe_login,steam,steam_id,faceit,faceit_id,matches,status,level,joined,approved,finished FROM people ORDER BY joined DESC")]
@app.get('/api/admin/rewards')
def reward_list(user=Depends(require_admin)):
    with connect() as c:return [dict(x) for x in c.execute("SELECT r.*,p.name,p.phone,p.icafe_login FROM rewards r JOIN people p ON p.id=r.person ORDER BY r.due DESC")]
@app.get('/api/admin/leaderboard')
def leaderboard(user=Depends(require_admin)):
    with connect() as c:return [dict(x) for x in c.execute("SELECT name,MIN(45,level-1) level,status,finished,approved FROM people WHERE status IN ('active','completed') ORDER BY level DESC,COALESCE((SELECT at FROM progress WHERE person=people.id AND level=MIN(45,people.level-1)),approved),id")]
@app.get('/api/admin/audit')
def audit(user=Depends(require_admin)):
    with connect() as c:return [dict(x) for x in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 200")]
def log(c,user,action,pid=None,sid=None,rid=None,details=None):
    c.execute("INSERT INTO audit(admin,action,person,submission,reward,details,at) VALUES(?,?,?,?,?,?,?)",
       (user,action,pid,sid,rid,json.dumps(details or {},ensure_ascii=False),stamp()))
@app.post('/api/admin/participants/{pid}/approve')
async def approve(pid:int,user=Depends(require_admin)):
    with connect() as c:
        p=c.execute("SELECT * FROM people WHERE id=? AND status='pending'",(pid,)).fetchone()
        if not p: raise HTTPException(404,'Ariza topilmadi')
        if not p['icafe_login']: raise HTTPException(400,'iCafe login ro‘yxatdan o‘tmagan.')
        if not p['steam_id'] or not p['steam_auth_encrypted']: raise HTTPException(400,'Steam OpenID va match-history ulanishini avval yakunlang.')
        if not p['faceit'] or not p['steam_id']: raise HTTPException(400,'FACEIT va Steam akkauntlarini ulashni yakunlang.')
        if not p['faceit_id'] or not p['faceit_steam_id']:
            try:
                verified=await verify_faceit_account(p['faceit'],steam_id=p['steam_id'],api_key=FACEIT_API_KEY)
            except FaceitError as exc:
                code=503 if exc.code in ('missing_api_key','api_key_rejected','unavailable','timeout','rate_limited') else 400
                raise HTTPException(code,str(exc))
            duplicate=c.execute("SELECT 1 FROM people WHERE id<>? AND faceit_id=? AND status IN ('draft','pending','active','completed')",(pid,verified.player_id)).fetchone()
            if duplicate: raise HTTPException(409,'Bu FACEIT akkaunti boshqa passga bog‘langan.')
            c.execute("UPDATE people SET faceit_id=?,faceit_steam_id=?,matches=? WHERE id=?",(verified.player_id,verified.steam_id,verified.verified_matches,pid))
            p=c.execute("SELECT * FROM people WHERE id=?",(pid,)).fetchone()
        duplicate=c.execute("SELECT 1 FROM people WHERE id<>? AND faceit_id=? AND status IN ('draft','pending','active','completed')",(pid,p['faceit_id'])).fetchone()
        if duplicate: raise HTTPException(409,'Bu FACEIT akkaunti boshqa passga bog‘langan.')
        if p['faceit_steam_id']!=p['steam_id']: raise HTTPException(400,'FACEIT akkaunti ulangan Steam akkauntiga mos emas; qayta tekshiring.')
        if (p['matches'] or 0)<100: raise HTTPException(400,'FACEIT uchun kamida 100 ta CS2 match API orqali tasdiqlanishi kerak.')
        c.execute("UPDATE people SET status='active',level=1,approved=? WHERE id=?",(stamp(),pid))
        log(c,user,'registration_approved',pid,details={'faceit':p['faceit']})
    await message(p['tg'],'Registratsiyangiz tasdiqlandi! /task yuborib 1-darajani boshlang.')
    return {'ok':True}
@app.post('/api/admin/participants/{pid}/reject')
async def reject(pid:int,req:Request,user=Depends(require_admin)):
    reason=(await req.json()).get('reason','').strip()
    if not reason: raise HTTPException(400,'Rad etish sababini kiriting')
    with connect() as c:
        p=c.execute("SELECT * FROM people WHERE id=? AND status='pending'",(pid,)).fetchone()
        if not p: raise HTTPException(404,'Ariza topilmadi')
        c.execute("UPDATE people SET status='rejected' WHERE id=?",(pid,)); log(c,user,'registration_rejected',pid,details={'reason':reason})
    await message(p['tg'],'Arizangiz rad etildi: '+reason); return {'ok':True}
@app.post('/api/admin/submissions/{sid}/review')
async def review(sid:int,req:Request,user=Depends(require_admin)):
    d=await req.json(); status=d.get('status'); reason=(d.get('reason') or '').strip()
    if status not in ('approved','rejected','needs_more_evidence'): raise HTTPException(400,'Holat noto‘g‘ri')
    if status!='approved' and not reason: raise HTTPException(400,'Izoh kiritish shart')
    with connect() as c:
        s=c.execute("SELECT s.*,p.tg,p.name,p.level current,p.status pstatus FROM submissions s JOIN people p ON p.id=s.person WHERE s.id=?",(sid,)).fetchone()
        if not s or s['status']!='pending': raise HTTPException(404,'Dalil topilmadi')
        if s['pstatus']!='active' or s['level']!=s['current']: raise HTTPException(409,'Joriy level mos emas')
        c.execute("UPDATE submissions SET status=?,reviewed=?,reviewer=?,note=? WHERE id=?",(status,stamp(),user,reason,sid))
        if status=='approved':
            lv=s['level']; nxt=lv+1; amount=task(lv)['reward_uzs']
            if amount:c.execute("INSERT OR IGNORE INTO rewards(person,level,amount,status,due) VALUES(?,?,?,'pending',?)",(s['person'],lv,amount,(datetime.now(timezone.utc)+timedelta(hours=24)).isoformat()))
            c.execute('INSERT OR REPLACE INTO progress(person,level,at) VALUES(?,?,?)',(s['person'],lv,stamp()))
            c.execute("UPDATE people SET level=?,status=?,finished=CASE WHEN ?=45 THEN ? ELSE finished END WHERE id=?",(nxt,'completed' if lv==45 else 'active',lv,stamp(),s['person']))
            log(c,user,'level_approved',s['person'],sid,details={'level':lv,'reward_uzs':amount})
            note='Daraja '+str(lv)+' tasdiqlandi. '
            if amount:note+='Bonus '+format(amount,',')+' so‘m siz ko‘rsatgan iCafe akkauntiga 24 soat ichida qo‘lda o‘tkaziladi. '
            note+=('Pass yakunlandi!' if lv==45 else 'Keyingi daraja: '+str(nxt)+'. /task yuboring.')
        else:
            log(c,user,'submission_'+status,s['person'],sid,details={'reason':reason})
            note=('Dalil rad etildi: ' if status=='rejected' else 'Qo‘shimcha dalil so‘raldi: ')+reason+' Qayta yuborish uchun /submit.'
    await message(s['tg'],note); return {'ok':True}
@app.post('/api/admin/rewards/{rid}/paid')
async def paid(rid:int,user=Depends(require_admin)):
    with connect() as c:
        r=c.execute("SELECT * FROM rewards WHERE id=?",(rid,)).fetchone()
        if not r:raise HTTPException(404,'Bonus yo‘q')
        if r['status']=='paid':raise HTTPException(409,'Avval to‘langan')
        c.execute("UPDATE rewards SET status='paid',paid=?,paid_by=? WHERE id=?",(stamp(),user,rid))
        log(c,user,'reward_paid',r['person'],rid=rid,details={'amount':r['amount'],'level':r['level']})
        p=c.execute("SELECT tg FROM people WHERE id=?",(r['person'],)).fetchone()
    await message(p['tg'],'Bonus '+format(r['amount'],',')+' so‘m iCafe balansiga o‘tkazildi.')
    return {'ok':True}
@app.get('/api/admin/submissions/{sid}/file')
async def file(sid:int,user=Depends(require_admin)):
    with connect() as c:s=c.execute("SELECT file_id FROM submissions WHERE id=?",(sid,)).fetchone()
    if not s or not s['file_id']:raise HTTPException(404,'Fayl yo‘q')
    if not TOKEN:raise HTTPException(503,'Bot token sozlanmagan')
    async with httpx.AsyncClient(timeout=60) as x:
        meta=(await x.get('https://api.telegram.org/bot'+TOKEN+'/getFile',params={'file_id':s['file_id']})).json()['result']
        f=await x.get('https://api.telegram.org/file/bot'+TOKEN+'/'+meta['file_path'])
        return Response(f.content,media_type=f.headers.get('content-type','application/octet-stream'),headers={'Content-Disposition':'inline'})
@app.get('/leaderboard')
def public_board():
    with connect() as c:rows=c.execute("SELECT name,MIN(45,level-1) level,status FROM people WHERE status IN ('active','completed') ORDER BY level DESC,COALESCE((SELECT at FROM progress WHERE person=people.id AND level=MIN(45,people.level-1)),approved),id LIMIT 100").fetchall()
    return [{'nickname':r['name'],'level':r['level'],'status':r['status']} for r in rows]

