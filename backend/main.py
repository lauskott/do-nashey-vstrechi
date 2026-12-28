
import os
import json
import base64
import logging
from datetime import datetime, date
from zoneinfo import ZoneInfo
from typing import Any

import httpx
from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger(__name__)

GITHUB_TOKEN = os.getenv('GITHUB_TOKEN', '')
GITHUB_REPO = os.getenv('GITHUB_REPO', 'lauskott/do-nashey-vstrechi')
GITHUB_BRANCH = os.getenv('GITHUB_BRANCH', 'main')
BOT_TOKEN = os.getenv('BOT_TOKEN', '')
ADMIN_ID = int(os.getenv('ADMIN_ID', '0'))
WEBHOOK_SECRET = os.getenv('TELEGRAM_WEBHOOK_SECRET', '')
ADMIN_API_KEY = os.getenv('ADMIN_API_KEY', '')
SITE_ORIGIN = os.getenv('SITE_ORIGIN', 'https://lauskott.github.io')
TZ = ZoneInfo('Asia/Vladivostok')
GITHUB_API = 'https://api.github.com'
LETTERS_FILE = 'letters.json'
pending_edit: dict[int, int] = {}

app = FastAPI(title='До нашей встречи API')
app.add_middleware(
    CORSMiddleware,
    allow_origins=[SITE_ORIGIN],
    allow_methods=['GET', 'PATCH'],
    allow_headers=['*']
)


def gh_headers():
    if not GITHUB_TOKEN:
        raise HTTPException(503, 'GITHUB_TOKEN not configured')
    return {
        'Authorization': f'Bearer {GITHUB_TOKEN}',
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'do-nashey-vstrechi',
    }


async def gh_get_contents(path):
    url = f'{GITHUB_API}/repos/{GITHUB_REPO}/contents/{path}'
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(
            url,
            headers=gh_headers(),
            params={'ref': GITHUB_BRANCH}
        )
        r.raise_for_status()
        data = r.json()
        return base64.b64decode(data['content']), data['sha']


async def gh_put_contents(path, content, sha, msg):
    url = f'{GITHUB_API}/repos/{GITHUB_REPO}/contents/{path}'
    encoded = base64.b64encode(content.encode()).decode()
    payload = {
        'message': msg,
        'content': encoded,
        'sha': sha,
        'branch': GITHUB_BRANCH
    }
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.put(url, headers=gh_headers(), json=payload)
        r.raise_for_status()
        return r.json()


async def load_letters():
    raw, sha = await gh_get_contents(LETTERS_FILE)
    return json.loads(raw.decode('utf-8')), sha


async def save_letters(letters, sha, msg='Update letters.json'):
    await gh_put_contents(
        LETTERS_FILE,
        json.dumps(letters, ensure_ascii=False, indent=2),
        sha,
        msg
    )


def is_open(letter):
    od = letter.get('open_date', '')
    if not od:
        return False

    try:
        d = date.fromisoformat(od)
    except (ValueError, TypeError):
        return False

    now = datetime.now(TZ)
    today = now.date()

    if od == '2026-12-28':
        return True

    if d < today:
        return True

    if d == today:
        return now.hour >= 12

    return False


@app.get('/health')
async def health():
    return {'status': 'ok'}


@app.get('/api/letters')
async def get_letters():
    letters, _ = await load_letters()
    result = []

    for l in letters:
        if is_open(l):
            result.append({
                'id': l.get('id'),
                'open_date': l.get('open_date', ''),
                'title': l.get('title', ''),
                'content': l.get('content', ''),
            })
        else:
            result.append({
                'id': l.get('id'),
                'open_date': l.get('open_date', ''),
                'title': '',
                'content': '',
            })

    return result


def check_admin(auth):
    if not ADMIN_API_KEY:
        raise HTTPException(503, 'ADMIN_API_KEY not configured')
    if not auth or not auth.startswith('Bearer '):
        raise HTTPException(401, 'Unauthorized')
    if auth[7:] != ADMIN_API_KEY:
        raise HTTPException(401, 'Invalid API key')


@app.patch('/admin/letters/{lid}')
async def patch_letter(
    lid: int,
    request: Request,
    authorization: str = Header('')
):
    check_admin(authorization)
    letters, sha = await load_letters()
    target = next((l for l in letters if l.get('id') == lid), None)

    if not target:
        raise HTTPException(404, 'Letter not found')

    if is_open(target):
        raise HTTPException(403, 'Cannot edit an opened letter')

    body = await request.json()
    new_content = body.get('content')

    if new_content is None:
        raise HTTPException(400, 'Missing content field')

    target['content'] = new_content
    await save_letters(letters, sha, f'Update content of letter {lid}')

    return {
        'id': target.get('id'),
        'title': target.get('title', ''),
        'content': target.get('content', ''),
    }


async def tg_send(chat_id, text, markup=None):
    if not BOT_TOKEN:
        return

    payload = {
        'chat_id': chat_id,
        'text': text,
        'parse_mode': 'HTML'
    }

    if markup:
        payload['reply_markup'] = markup

    async with httpx.AsyncClient(timeout=20) as c:
        try:
            response = await c.post(
                f'https://api.telegram.org/bot{BOT_TOKEN}/sendMessage',
                json=payload
            )
            response.raise_for_status()
        except Exception as e:
            logger.error('TG send failed: %s', e)


async def tg_answer_cb(cb_id, text=''):
    if not BOT_TOKEN:
        return

    async with httpx.AsyncClient(timeout=15) as c:
        try:
            await c.post(
                f'https://api.telegram.org/bot{BOT_TOKEN}/answerCallbackQuery',
                json={
                    'callback_query_id': cb_id,
                    'text': text
                },
            )
        except Exception:
            pass


@app.post('/webhook/telegram')
async def tg_webhook(request: Request):
    if WEBHOOK_SECRET:
        if request.headers.get(
            'X-Telegram-Bot-Api-Secret-Token', ''
        ) != WEBHOOK_SECRET:
            raise HTTPException(401, 'Unauthorized')

    update = await request.json()
    await handle_update(update)
    return {'ok': True}


async def handle_update(update):
    if 'callback_query' in update:
        cq = update['callback_query']
        cid = cq.get('message', {}).get('chat', {}).get('id')
        data = cq.get('data', '')
        cbi = cq.get('id', '')

        if not cid or cid != ADMIN_ID:
            await tg_answer_cb(cbi)
            return

        if data.startswith('edit_'):
            try:
                lid = int(data[5:])
            except ValueError:
                await tg_answer_cb(cbi, 'Invalid letter')
                return

            letters, _ = await load_letters()
            target = next(
                (l for l in letters if l.get('id') == lid),
                None
            )

            if not target:
                await tg_answer_cb(cbi, 'Not found')
                return

            if is_open(target):
                await tg_answer_cb(cbi, 'Letter already opened')
                return

            pending_edit[cid] = lid
            title = target.get('title', '')

            await tg_answer_cb(cbi, f'Letter #{lid}')
            await tg_send(
                cid,
                f'Editing letter #{lid} "{title}"\n'
                'Send new content or /cancel.',
            )

        return

    if 'message' not in update:
        return

    msg = update['message']
    cid = msg.get('chat', {}).get('id')
    text = msg.get('text', '').strip()

    # Приветствие для Ксюши с кнопкой перехода на сайт
    if text == '/start':
        await tg_send(
            cid,
            'Привет, моя Зайка! ❤️\n\n'
            'Я храню для тебя маленькую историю — '
            '18 писем, по одному на каждый день.\n\n'
            'Заглядывай сюда каждый день, чтобы открывать '
            'новые послания. Я буду ждать тебя! 💌',
            markup={
                'inline_keyboard': [[
                    {
                        'text': 'Открыть нашу историю ❤️',
                        'url': 'https://lauskott.github.io/do-nashey-vstrechi/'
                    }
                ]]
            }
        )
        return

    # Команды администратора доступны только владельцу
    if cid != ADMIN_ID:
        return

    if text == '/cancel':
        pending_edit.pop(cid, None)
        await tg_send(cid, 'Cancelled.')
        return

    if text == '/admin':
        letters, _ = await load_letters()
        unopened = [l for l in letters if not is_open(l)]

        if not unopened:
            await tg_send(cid, 'No unopened letters.')
            return

        buttons = []

        for l in unopened:
            lid = l.get('id', '?')
            t = l.get('title', '')[:40]
            buttons.append([{
                'text': f'#{lid} {t}',
                'callback_data': f'edit_{lid}'
            }])

        await tg_send(
            cid,
            f'{len(unopened)} unopened letter(s). Select to edit:',
            markup={'inline_keyboard': buttons},
        )
        return

    if cid in pending_edit:
        lid = pending_edit[cid]
        letters, sha = await load_letters()
        target = next(
            (l for l in letters if l.get('id') == lid),
            None
        )

        if not target:
            pending_edit.pop(cid, None)
            await tg_send(cid, 'Letter not found.')
            return

        if is_open(target):
            pending_edit.pop(cid, None)
            await tg_send(cid, 'Letter now opened, cannot edit.')
            return

        target['content'] = text
        await save_letters(
            letters,
            sha,
            f'Update content of letter {lid}'
        )
        pending_edit.pop(cid, None)
        await tg_send(cid, f'Letter #{lid} updated.')
