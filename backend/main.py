import os
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any
import httpx
from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware

BOT_TOKEN = os.getenv('BOT_TOKEN', '')
ADMIN_ID = int(os.getenv('ADMIN_ID', '0'))
SUPABASE_URL = os.getenv('SUPABASE_URL', '').rstrip('/')
SUPABASE_KEY = os.getenv('SUPABASE_SERVICE_ROLE_KEY', '')
WEBHOOK_SECRET = os.getenv('TELEGRAM_WEBHOOK_SECRET', '')
ADMIN_API_KEY = os.getenv('ADMIN_API_KEY', '')
SITE_ORIGIN = os.getenv('SITE_ORIGIN', 'https://lauskott.github.io')
TZ = ZoneInfo('Asia/Vladivostok')
pending_edit: dict[int, int] = {}

app = FastAPI(title='До нашей встречи API')
app.add_middleware(CORSMiddleware, allow_origins=[SITE_ORIGIN], allow_methods=['GET'], allow_headers=['*'])

def db_headers():
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise HTTPException(503, 'Database is not configured')
    return {'apikey': SUPABASE_KEY, 'Authorization': f'Bearer {SUPABASE_KEY}', 'Content-Type': 'application/json'}

async def db_get(params: dict | None = None):
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(f'{SUPABASE_URL}/rest/v1/letters', headers=db_headers(), params=params or {'select':'*','order':'id.asc'})
        r.raise_for_status()
    return r.json()

async def db_patch(letter_id: int, data: dict):
    h = db_headers(); h['Prefer'] = 'return=representation'
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.patch(f'{SUPABASE_URL}/rest/v1/letters', headers=h, params={'id':f'eq.{letter_id}'}, json=data)
        r.raise_for_status()
    return r.json()

def is_open(item: dict) -> bool:
    day = datetime.strptime(item['open_date'], '%Y-%m-%d').date()
    now = datetime.now(TZ)
    return day.__lt__(now.date()) or (day == now.date() and now.hour.__ge__(12))

async def tg(method: str, payload: dict):
    if not BOT_TOKEN: raise RuntimeError('BOT_TOKEN is not configured')
    async with httpx.AsyncClient(timeout=25) as c:
        r = await c.post(f'https://api.telegram.org/bot{BOT_TOKEN}/{method}', json=payload)
        r.raise_for_status(); data = r.json()
    if not data.get('ok'): raise RuntimeError(data.get('description', 'Telegram API error'))
    return data.get('result')

async def send(chat_id: int, message: str, keyboard=None):
    p: dict[str, Any] = {'chat_id':chat_id, 'text':message}
    if keyboard is not None: p['reply_markup'] = {'inline_keyboard':keyboard}
    await tg('sendMessage', p)

@app.get('/health')
async def health(): return {'ok':True, 'service':'do-nashey-vstrechi'}

@app.get('/api/letters')
async def public_letters():
    items = await db_get({'select':'id,open_date,title,content,published','order':'id.asc'})
    return [{'id':x['id'], 'open_date':x['open_date'], 'title':x['title'] if is_open(x) else None, 'content':x['content'] if is_open(x) else None, 'published':x.get('published',True), 'is_open':is_open(x)} for x in items]

async def admin_panel(chat_id: int):
    items = await db_get({'select':'id,open_date,title','order':'id.asc'})
    rows = [[{'text':f"✉️ {x['id']}. {x['title']} ({x['open_date']})", 'callback_data':f"edit:{x['id']}"}] for x in items if not is_open(x)]
    await send(chat_id, 'Выбери закрытое письмо для редактирования. Открытые письма неизменяемы ❤️', rows or [[{'text':'Все письма уже открыты','callback_data':'noop'}]])

@app.post('/telegram/webhook')
async def webhook(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    if not WEBHOOK_SECRET or x_telegram_bot_api_secret_token != WEBHOOK_SECRET: raise HTTPException(403, 'Invalid webhook secret')
    update = await request.json(); msg = update.get('message')
    if msg:
        chat_id = msg['chat']['id']; user_id = msg['from']['id']; text = (msg.get('text') or '').strip()
        if user_id != ADMIN_ID:
            if text.startswith('/start'): await send(chat_id, 'Привет, Зайка! ❤️ Твои письма ждут тебя на сайте.')
            return {'ok':True}
        if text.startswith(('/start','/admin','/list')):
            pending_edit.pop(chat_id, None); await admin_panel(chat_id)
        elif chat_id in pending_edit and text:
            letter_id = pending_edit.pop(chat_id); items = await db_get({'id':f'eq.{letter_id}','select':'*','limit':'1'})
            if not items or is_open(items[0]): await send(chat_id, 'Письмо уже открыто или не найдено.')
            else:
                await db_patch(letter_id, {'content':text}); await send(chat_id, f'Текст письма №{letter_id} обновлён ❤️\n\nОтправь /admin для продолжения.')
        elif text.startswith('/help'): await send(chat_id, 'Команды: /admin — выбрать закрытое письмо. После выбора отправь новый текст. Открытые письма нельзя изменить.')
        else: await send(chat_id, 'Используй /admin и выбери закрытое письмо.')
    cb = update.get('callback_query')
    if cb:
        await tg('answerCallbackQuery', {'callback_query_id':cb['id']})
        if cb['from']['id'] == ADMIN_ID and (cb.get('data') or '').startswith('edit:'):
            letter_id = int(cb['data'].split(':')[1]); items = await db_get({'id':f'eq.{letter_id}','select':'*','limit':'1'})
            chat_id = cb['message']['chat']['id']
            if not items or is_open(items[0]): await send(chat_id, 'Письмо уже открыто или не найдено.')
            else:
                pending_edit[chat_id] = letter_id
                await send(chat_id, f"Выбрано письмо №{letter_id}: {items[0]['title']}\nОтправь следующим сообщением новый текст. Для отмены отправь /admin.")
    return {'ok':True}

@app.patch('/admin/letters/{letter_id}')
async def update_letter(letter_id: int, request: Request, authorization: str | None = Header(default=None)):
    if not ADMIN_API_KEY or authorization != f'Bearer {ADMIN_API_KEY}': raise HTTPException(403, 'Forbidden')
    body = await request.json(); items = await db_get({'id':f'eq.{letter_id}','select':'*','limit':'1'})
    if not items: raise HTTPException(404, 'Letter not found')
    if is_open(items[0]): raise HTTPException(409, 'Opened letters are immutable')
    allowed = {k:body[k] for k in ('title','content','open_date','published') if k in body}
    if not allowed: raise HTTPException(400, 'No editable fields supplied')
    changed = await db_patch(letter_id, allowed)
    return {'ok':True, 'letter':changed[0] if changed else None}
