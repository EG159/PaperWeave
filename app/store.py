import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / 'jobs.sqlite3'
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('''CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, filename TEXT NOT NULL, status TEXT NOT NULL,
                progress INTEGER DEFAULT 0, stage TEXT DEFAULT '', options TEXT NOT NULL,
                created TEXT NOT NULL, updated TEXT NOT NULL, result TEXT, error TEXT)''')

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def recover(self):
        with self.connect() as db:
            db.execute("UPDATE jobs SET status='failed', error='err.interrupted', updated=? WHERE status IN ('queued','running','cancel_requested')", (now(),))

    def start(self, job_id):
        with self.connect() as db:
            changed = db.execute("UPDATE jobs SET status='running', stage='stage.preparing', progress=3, updated=? WHERE id=? AND status='queued'", (now(), job_id)).rowcount
        return bool(changed)

    def finish(self, job_id, status, stage, result):
        with self.connect() as db:
            changed = db.execute("UPDATE jobs SET status=?, stage=?, result=?, progress=100, updated=? WHERE id=? AND status='running'",
                (status, stage, json.dumps(result, ensure_ascii=False), now(), job_id)).rowcount
        return bool(changed)

    def create(self, job_id, filename, options):
        with self.connect() as db:
            db.execute('INSERT INTO jobs(id,filename,status,options,created,updated) VALUES(?,?,?,?,?,?)',
                (job_id, filename, 'queued', json.dumps(options, ensure_ascii=False), now(), now()))

    def update(self, job_id, **fields):
        allowed = {'status', 'progress', 'stage', 'result', 'error'}
        if not fields.keys() <= allowed:
            raise ValueError('Invalid update')
        if isinstance(fields.get('result'), dict):
            fields['result'] = json.dumps(fields['result'], ensure_ascii=False)
        fields['updated'] = now()
        with self.connect() as db:
            db.execute('UPDATE jobs SET ' + ','.join(f'{key}=?' for key in fields) + ' WHERE id=?', (*fields.values(), job_id))

    @staticmethod
    def decode(row):
        value = dict(row)
        value['options'] = json.loads(value['options'])
        value['result'] = json.loads(value['result']) if value['result'] else None
        return value

    def get(self, job_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
        return self.decode(row) if row else None

    def list(self):
        with self.connect() as db:
            return [self.decode(row) for row in db.execute('SELECT * FROM jobs ORDER BY created DESC LIMIT 50')]

    def active_count(self):
        with self.connect() as db:
            return db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running','cancel_requested')").fetchone()[0]

    def delete(self, job_id):
        with self.connect() as db:
            db.execute('DELETE FROM jobs WHERE id=?', (job_id,))
