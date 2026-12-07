"""Local task tracker with two test organisations."""
import hmac
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DB_PATH = Path(os.environ.get('DB_PATH', '/data/tasks.sqlite'))
TOKENS = {
    'A': os.environ.get('TENANT_A_TOKEN', 'demo-a-token'),
    'B': os.environ.get('TENANT_B_TOKEN', 'demo-b-token'),
}


def connect():
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


def initialise():
    if not all(TOKENS.values()) or TOKENS['A'] == TOKENS['B']:
        raise ValueError('Test tokens must be nonempty and different')
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db, db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS tenants (
                id TEXT PRIMARY KEY, name TEXT NOT NULL,
                plan TEXT NOT NULL, task_limit INTEGER NOT NULL CHECK(task_limit>0)
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL REFERENCES tenants(id),
                title TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('open','completed')),
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS tasks_by_tenant ON tasks(tenant_id);
        ''')
        db.executemany('INSERT OR IGNORE INTO tenants VALUES(?,?,?,?)', [
            ('A', 'Company A', 'Basic', 3), ('B', 'Company B', 'Plus', 10)])


class APIError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class Handler(BaseHTTPRequestHandler):
    server_version = 'TaskTracker/1.0'

    def reply(self, status, body):
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        if status == 401:
            self.send_header('WWW-Authenticate', 'Bearer')
        self.end_headers()
        self.wfile.write(raw)

    def tenant(self):
        auth = self.headers.get('Authorization', '')
        if not auth.startswith('Bearer '):
            raise APIError(401, 'Invalid or missing token')
        value = auth[7:].encode()
        for tenant_id, token in TOKENS.items():
            if hmac.compare_digest(value, token.encode()):
                return tenant_id
        raise APIError(401, 'Invalid or missing token')

    def body(self):
        if self.headers.get_content_type() != 'application/json':
            raise APIError(415, 'Use application/json')
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 16384:
                raise APIError(400, 'Invalid body size')
            value = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeDecodeError):
            raise APIError(400, 'Invalid JSON')
        if not isinstance(value, dict):
            raise APIError(400, 'Expected a JSON object')
        return value

    def dispatch(self):
        try:
            self.handle_request()
        except APIError as exc:
            self.reply(exc.status, {'error': exc.message})
        except sqlite3.Error:
            self.reply(503, {'error': 'Database unavailable'})

    def handle_request(self):
        method, path = self.command, self.path
        if method == 'GET' and path == '/health':
            self.reply(200, {'status': 'ok'})
            return
        tenant = self.tenant()
        match = re.fullmatch(r'/tasks/([1-9][0-9]{0,17})', path)
        with closing(connect()) as db:
            if method == 'GET' and path == '/tasks':
                rows = db.execute('SELECT * FROM tasks WHERE tenant_id=? ORDER BY id',
                                  (tenant,)).fetchall()
                self.reply(200, [dict(row) for row in rows])
            elif method == 'POST' and path == '/tasks':
                body = self.body()
                title = body.get('title')
                if set(body) != {'title'} or not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
                    raise APIError(400, 'Supply only a title of 1 to 200 characters')
                # Reserve the SQLite write lock before counting the allowance.
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    limit = db.execute('SELECT task_limit FROM tenants WHERE id=?', (tenant,)).fetchone()[0]
                    count = db.execute('SELECT COUNT(*) FROM tasks WHERE tenant_id=?', (tenant,)).fetchone()[0]
                    if count >= limit:
                        raise APIError(409, 'Task limit reached')
                    task_id = db.execute(
                        'INSERT INTO tasks(tenant_id,title,status,created_at) VALUES(?,?,?,?)',
                        (tenant, title.strip(), 'open', datetime.now(timezone.utc).isoformat())
                    ).lastrowid
                    row = db.execute('SELECT * FROM tasks WHERE id=? AND tenant_id=?',
                                     (task_id, tenant)).fetchone()
                self.reply(201, dict(row))
            elif method in ('GET', 'PATCH') and match:
                task_id = int(match.group(1))
                if method == 'GET':
                    row = db.execute('SELECT * FROM tasks WHERE id=? AND tenant_id=?',
                                     (task_id, tenant)).fetchone()
                else:
                    body = self.body()
                    if body != {'status': 'completed'}:
                        raise APIError(400, 'Supply only status: completed')
                    with db:
                        cursor = db.execute('UPDATE tasks SET status=? WHERE id=? AND tenant_id=?',
                                            ('completed', task_id, tenant))
                        row = None if cursor.rowcount == 0 else db.execute(
                            'SELECT * FROM tasks WHERE id=? AND tenant_id=?', (task_id, tenant)).fetchone()
                if row is None:
                    raise APIError(404, 'Task not found')
                self.reply(200, dict(row))
            else:
                raise APIError(404, 'Route not found')

    do_GET = dispatch
    do_POST = dispatch
    do_PATCH = dispatch


if __name__ == '__main__':
    initialise()
    address = (os.environ.get('BIND_HOST', '0.0.0.0'), int(os.environ.get('PORT', '8080')))
    server = ThreadingHTTPServer(address, Handler)
    print(f'Task Tracker listening on {address[0]}:{address[1]}', flush=True)
    server.serve_forever()
