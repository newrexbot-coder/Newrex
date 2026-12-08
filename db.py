import json
import asyncpg

pool: asyncpg.Pool | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT PRIMARY KEY,
    name TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS channels (
    chat_id BIGINT PRIMARY KEY,
    link TEXT NOT NULL,
    title TEXT,
    is_main BOOLEAN DEFAULT FALSE
);
CREATE TABLE IF NOT EXISTS join_requests (
    chat_id BIGINT,
    user_id BIGINT,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS admins (
    user_id BIGINT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS tests (
    code TEXT PRIMARY KEY,
    owner_id BIGINT UNIQUE NOT NULL,
    owner_name TEXT,
    answers TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS results (
    test_code TEXT,
    taker_id BIGINT,
    taker_name TEXT,
    score INT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (test_code, taker_id)
);
CREATE TABLE IF NOT EXISTS sessions (
    user_id BIGINT PRIMARY KEY,
    kind TEXT NOT NULL,
    test_code TEXT DEFAULT '',
    idx INT DEFAULT 0,
    answers TEXT DEFAULT '[]',
    extra TEXT DEFAULT ''
);
"""


async def init(dsn: str):
    global pool
    # statement_cache_size=0 — Supabase pooler (pgbouncer) bilan ishlashi uchun
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5, statement_cache_size=0)
    async with pool.acquire() as c:
        await c.execute(SCHEMA)


# ---------- users ----------
async def add_user(uid: int, name: str):
    await pool.execute(
        "INSERT INTO users(user_id, name) VALUES($1,$2) "
        "ON CONFLICT (user_id) DO UPDATE SET name=EXCLUDED.name",
        uid, name,
    )


async def stats():
    return await pool.fetchrow(
        "SELECT (SELECT count(*) FROM users) AS users,"
        " (SELECT count(*) FROM users WHERE created_at > now() - interval '1 day') AS users_today,"
        " (SELECT count(*) FROM tests) AS tests,"
        " (SELECT count(*) FROM results) AS results"
    )


# ---------- channels ----------
async def channels():
    return await pool.fetch("SELECT * FROM channels ORDER BY is_main DESC, chat_id")


async def upsert_main_channel(chat_id: int, link: str, title: str = "Newrex"):
    await pool.execute(
        "INSERT INTO channels(chat_id, link, title, is_main) VALUES($1,$2,$3,TRUE) "
        "ON CONFLICT (chat_id) DO UPDATE SET link=EXCLUDED.link, is_main=TRUE",
        chat_id, link, title,
    )


async def add_channel(chat_id: int, link: str, title: str):
    await pool.execute(
        "INSERT INTO channels(chat_id, link, title, is_main) VALUES($1,$2,$3,FALSE) "
        "ON CONFLICT (chat_id) DO UPDATE SET link=EXCLUDED.link, title=EXCLUDED.title",
        chat_id, link, title,
    )


async def del_channel(chat_id: int):
    await pool.execute("DELETE FROM channels WHERE chat_id=$1 AND is_main=FALSE", chat_id)


async def add_join_request(chat_id: int, user_id: int):
    await pool.execute(
        "INSERT INTO join_requests(chat_id, user_id) VALUES($1,$2) ON CONFLICT DO NOTHING",
        chat_id, user_id,
    )


async def has_join_request(chat_id: int, user_id: int) -> bool:
    return bool(await pool.fetchval(
        "SELECT 1 FROM join_requests WHERE chat_id=$1 AND user_id=$2", chat_id, user_id
    ))


# ---------- admins ----------
async def admins():
    return [r["user_id"] for r in await pool.fetch("SELECT user_id FROM admins ORDER BY user_id")]


async def add_admin(uid: int):
    await pool.execute("INSERT INTO admins(user_id) VALUES($1) ON CONFLICT DO NOTHING", uid)


async def del_admin(uid: int):
    await pool.execute("DELETE FROM admins WHERE user_id=$1", uid)


async def is_admin_db(uid: int) -> bool:
    return bool(await pool.fetchval("SELECT 1 FROM admins WHERE user_id=$1", uid))


# ---------- tests ----------
async def get_test(code: str):
    return await pool.fetchrow("SELECT * FROM tests WHERE code=$1", code)


async def get_test_by_owner(owner_id: int):
    return await pool.fetchrow("SELECT * FROM tests WHERE owner_id=$1", owner_id)


async def save_test(owner_id: int, owner_name: str, new_code: str, answers: list[int]) -> str:
    """Yangi test yaratadi yoki egasining eski testini (kodini saqlab) yangilaydi. Kodni qaytaradi."""
    async with pool.acquire() as c:
        async with c.transaction():
            row = await c.fetchrow(
                "INSERT INTO tests(code, owner_id, owner_name, answers) VALUES($1,$2,$3,$4) "
                "ON CONFLICT (owner_id) DO UPDATE SET answers=EXCLUDED.answers, owner_name=EXCLUDED.owner_name "
                "RETURNING code",
                new_code, owner_id, owner_name, json.dumps(answers),
            )
            code = row["code"]
            await c.execute("DELETE FROM results WHERE test_code=$1", code)
            return code


# ---------- results ----------
async def add_result(code: str, taker_id: int, taker_name: str, score: int):
    await pool.execute(
        "INSERT INTO results(test_code, taker_id, taker_name, score) VALUES($1,$2,$3,$4) "
        "ON CONFLICT DO NOTHING",
        code, taker_id, taker_name, score,
    )


async def get_result(code: str, taker_id: int):
    return await pool.fetchrow(
        "SELECT * FROM results WHERE test_code=$1 AND taker_id=$2", code, taker_id
    )


async def list_results(code: str, limit: int = 30):
    return await pool.fetch(
        "SELECT * FROM results WHERE test_code=$1 ORDER BY created_at DESC LIMIT $2", code, limit
    )


async def results_summary(code: str):
    return await pool.fetchrow(
        "SELECT count(*) AS n, COALESCE(round(avg(score)),0) AS avg FROM results WHERE test_code=$1", code
    )


# ---------- sessions ----------
async def get_session(uid: int):
    return await pool.fetchrow("SELECT * FROM sessions WHERE user_id=$1", uid)


async def set_session(uid: int, kind: str, test_code: str = "", idx: int = 0,
                      answers: list[int] | None = None, extra: str = ""):
    await pool.execute(
        "INSERT INTO sessions(user_id, kind, test_code, idx, answers, extra) VALUES($1,$2,$3,$4,$5,$6) "
        "ON CONFLICT (user_id) DO UPDATE SET kind=EXCLUDED.kind, test_code=EXCLUDED.test_code, "
        "idx=EXCLUDED.idx, answers=EXCLUDED.answers, extra=EXCLUDED.extra",
        uid, kind, test_code, idx, json.dumps(answers or []), extra,
    )


async def del_session(uid: int):
    await pool.execute("DELETE FROM sessions WHERE user_id=$1", uid)
