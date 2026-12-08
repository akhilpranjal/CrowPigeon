"""HTTP routes.

The URL layout is unchanged (`/`, `/room/`, `/waiting/`, `/inbox/`,
`/approve/<id>/`, `/reject/<id>/`, `/leave/`), and the same templates are
rendered server-side.
"""

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from . import security
from .models import Message, Room, RoomMember
from .realtime import get_broadcaster
from .templating import templates

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def get_db(request: Request) -> AsyncSession:
    """Reuse the session opened by SessionMiddleware for this request."""
    return request.state.db


DB = Depends(get_db)


def current_session(request):
    return request.state.session


def render(request: Request, name: str, context=None, status_code: int = 200):
    data = {'request': request}
    if context:
        data.update(context)
    return templates.TemplateResponse(request, name, data, status_code=status_code)


def redirect(location: str):
    return RedirectResponse(location, status_code=303)


def with_csrf(request: Request, context=None):
    data = dict(context or {})
    data['csrf_token'] = security.ensure_csrf(current_session(request))
    return data


def field(form, name):
    value = form.get(name)
    return value if isinstance(value, str) else ''


def csrf_failed():
    return PlainTextResponse('CSRF verification failed.', status_code=403)


async def find_member(db, room_id, session_key):
    return await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room_id,
            RoomMember.session_key == session_key,
        )
    )


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@router.get('/')
async def home(request: Request, db: AsyncSession = DB):
    """Landing page; resumes the visitor's room if they already have one."""
    session = current_session(request)
    room_id = session.get('room_id')
    username = session.get('username')

    if room_id and username:
        room = await db.get(Room, room_id)
        if room is None:
            session.flush()
        else:
            member = await find_member(db, room.id, session.session_key)
            if member is None:
                session.flush()
            elif member.status == 'approved':
                return redirect('/room/')
            elif member.status in {'pending', 'rejected'}:
                return redirect('/waiting/')

    return render(request, 'home.html', with_csrf(request))


@router.post('/')
async def home_submit(request: Request, db: AsyncSession = DB):
    """Create a room, or submit a join request for an existing one."""
    session = current_session(request)
    form = await request.form()

    if not security.csrf_ok(session, field(form, security.CSRF_FORM_FIELD)):
        return csrf_failed()

    username = field(form, 'username').strip()
    room_name = field(form, 'room').strip()
    password = field(form, 'password')
    action = (field(form, 'action') or 'join').strip().lower()

    if not username or not room_name or not password:
        return render(request, 'home.html', with_csrf(request, {
            'error': 'Username, room name, and password are required.',
        }))

    session['username'] = username

    # -- Create a new room --
    if action == 'create':
        existing = await db.scalar(
            select(Room.id).where(func.lower(Room.name) == room_name.lower()).limit(1)
        )
        if existing is not None:
            return render(request, 'home.html', with_csrf(request, {
                'error': 'A room with this name already exists. Try joining it instead.',
            }))

        hashed = await run_in_threadpool(security.make_password, password)
        room = Room(name=room_name, password=hashed, owner_session=session.session_key)
        db.add(room)
        await db.flush()

        db.add(RoomMember(
            room_id=room.id,
            username=username,
            session_key=session.session_key,
            status='approved',
        ))
        session['room_id'] = room.id
        session['room_name'] = room.name
        await db.commit()
        return redirect('/room/')

    # -- Join an existing room --
    room = await db.scalar(select(Room).where(Room.name == room_name).limit(1))
    if room is None:
        return render(request, 'home.html', with_csrf(request, {
            'error': 'Room not found. Create it first or check the room name.',
        }))

    password_ok = await run_in_threadpool(security.check_password, password, room.password)
    if not password_ok:
        return render(request, 'home.html', with_csrf(request, {
            'error': 'Wrong room password.',
        }))

    member = await find_member(db, room.id, session.session_key)
    if member is None:
        member = RoomMember(
            room_id=room.id,
            username=username,
            session_key=session.session_key,
            status='pending',
        )
        db.add(member)
    else:
        member.username = username
        if member.status != 'approved':
            member.status = 'pending'

    session['room_id'] = room.id
    session['room_name'] = room.name
    await db.commit()

    # Let everyone already in the room refresh the pending-request badge.
    if member.status == 'pending':
        pending_count = await db.scalar(
            select(func.count())
            .select_from(RoomMember)
            .where(RoomMember.room_id == room.id, RoomMember.status == 'pending')
        )
        await get_broadcaster().publish(room.id, {
            'type': 'pending_count',
            'count': pending_count or 0,
        })

    if member.status == 'approved':
        return redirect('/room/')
    return redirect('/waiting/')


@router.get('/waiting/')
async def waiting(request: Request, db: AsyncSession = DB):
    """Shown while a join request is pending or after it was rejected."""
    session = current_session(request)
    room_id = session.get('room_id')
    if not room_id:
        return redirect('/')

    room = await db.get(Room, room_id)
    if room is None:
        session.flush()
        return redirect('/')

    member = await find_member(db, room.id, session.session_key)
    if member is None:
        session.flush()
        return redirect('/')

    if member.status == 'approved':
        return redirect('/room/')
    if member.status == 'rejected':
        return render(request, 'waiting.html', {'rejected': True})

    return render(request, 'waiting.html')


@router.get('/room/')
async def room_view(request: Request, db: AsyncSession = DB):
    """The chat room itself; approved members only."""
    session = current_session(request)
    if 'username' not in session or 'room_id' not in session:
        return redirect('/')

    chat_room = await db.get(Room, session['room_id'])
    if chat_room is None:
        session.flush()
        return redirect('/')

    approved = await db.scalar(
        select(RoomMember.id).where(
            RoomMember.room_id == chat_room.id,
            RoomMember.session_key == session.session_key,
            RoomMember.status == 'approved',
        )
    )
    if approved is None:
        return redirect('/waiting/')

    messages = (await db.scalars(
        select(Message)
        .where(Message.room_id == chat_room.id)
        .order_by(Message.timestamp)
    )).all()

    is_owner = chat_room.owner_session == session.session_key

    pending_requests = []
    if is_owner:
        pending_requests = (await db.scalars(
            select(RoomMember)
            .where(RoomMember.room_id == chat_room.id, RoomMember.status == 'pending')
            .order_by(RoomMember.requested_at)
        )).all()

    approved_members = (await db.scalars(
        select(RoomMember)
        .where(RoomMember.room_id == chat_room.id, RoomMember.status == 'approved')
        .order_by(RoomMember.username)
    )).all()

    owner_member = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == chat_room.id,
            RoomMember.session_key == chat_room.owner_session,
            RoomMember.status == 'approved',
        )
    )

    return render(request, 'room.html', {
        'username': session['username'],
        'room': chat_room,
        'messages': messages,
        'is_owner': is_owner,
        'owner_username': owner_member.username if owner_member else '',
        'owner_pending_requests': pending_requests,
        'approved_members': approved_members,
    })


@router.get('/inbox/')
async def inbox(request: Request, db: AsyncSession = DB):
    """Owner inbox: pending requests across every room this session owns."""
    session = current_session(request)
    rooms = (await db.scalars(
        select(Room).where(Room.owner_session == session.session_key)
    )).all()

    if not rooms:
        return redirect('/')

    current_room = None
    room_id = session.get('room_id')
    if room_id:
        current_room = next((room for room in rooms if room.id == room_id), None)

    pending_requests = (await db.scalars(
        select(RoomMember)
        .where(
            RoomMember.room_id.in_([room.id for room in rooms]),
            RoomMember.status == 'pending',
        )
        .order_by(RoomMember.requested_at)
    )).all()

    return render(request, 'inbox.html', with_csrf(request, {
        'requests': pending_requests,
        'current_room': current_room,
    }))


# ---------------------------------------------------------------------------
# Owner actions
# ---------------------------------------------------------------------------

async def _decide(member_id, request: Request, db: AsyncSession, status: str):
    session = current_session(request)
    form = await request.form()

    if not security.csrf_ok(session, field(form, security.CSRF_FORM_FIELD)):
        return csrf_failed()

    member = await db.scalar(select(RoomMember).where(RoomMember.id == member_id))
    if member is None:
        return redirect('/inbox/')

    if member.room.owner_session != session.session_key:
        return redirect('/')

    member.status = status
    await db.commit()
    return redirect('/inbox/')


@router.post('/approve/{member_id}/')
async def approve(member_id: int, request: Request, db: AsyncSession = DB):
    """Approve a pending room-join request (owner only)."""
    return await _decide(member_id, request, db, 'approved')


@router.post('/reject/{member_id}/')
async def reject(member_id: int, request: Request, db: AsyncSession = DB):
    """Reject a pending room-join request (owner only)."""
    return await _decide(member_id, request, db, 'rejected')


@router.get('/leave/')
async def leave_room(request: Request):
    """Clear room session data and return home."""
    session = current_session(request)
    for key in ('room_id', 'room_name', 'username'):
        session.pop(key)
    return redirect('/')
