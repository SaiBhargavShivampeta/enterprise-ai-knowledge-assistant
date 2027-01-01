"""One publication transaction covers the file, its chunks and all vectors."""

import getpass
import hashlib
import os
import secrets
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("reader", "contributor", "steward", "operator")


class Database:
    def __init__(self, target=None):
        self.target = str(
            target or os.getenv("KNOWLEDGE_DB") or ROOT / "data" / "workspace.db"
        )
        self.pg = self.target.startswith("postgresql://")
        if not self.pg:
            Path(self.target).parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as q:
            if self.pg:
                q("CREATE EXTENSION IF NOT EXISTS vector")
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    q(
                        statement.replace(
                            "BLOB", "BYTEA" if self.pg else "BLOB"
                        ).replace("VEC_TYPE", "vector" if self.pg else "TEXT")
                    )

    @contextmanager
    def transaction(self):
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row

            conn = psycopg.connect(self.target, row_factory=dict_row, connect_timeout=4)
        else:
            conn = sqlite3.connect(self.target, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA secure_delete=ON")
        try:
            with conn:
                yield lambda sql, args=(): conn.execute(
                    sql.replace("?", "%s") if self.pg else sql, args
                )
        finally:
            conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS members(
 login TEXT PRIMARY KEY, tenant TEXT NOT NULL, role TEXT NOT NULL, salt TEXT NOT NULL, digest TEXT NOT NULL,
 UNIQUE(tenant,login));
CREATE TABLE IF NOT EXISTS sessions(
 digest TEXT PRIMARY KEY, login TEXT REFERENCES members(login) ON DELETE CASCADE, expires BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS docs(
 id TEXT PRIMARY KEY, tenant TEXT NOT NULL, owner TEXT NOT NULL, name TEXT NOT NULL, canonical TEXT NOT NULL,
 content BLOB NOT NULL, state TEXT NOT NULL, lease TEXT, until_at BIGINT DEFAULT 0, attempts INTEGER DEFAULT 0,
 pages INTEGER DEFAULT 0, model TEXT NOT NULL, UNIQUE(tenant,owner,canonical), UNIQUE(tenant,id),
 FOREIGN KEY(tenant,owner) REFERENCES members(tenant,login));
CREATE TABLE IF NOT EXISTS grants(
 tenant TEXT NOT NULL, doc TEXT NOT NULL, login TEXT NOT NULL, PRIMARY KEY(doc,login),
 FOREIGN KEY(tenant,doc) REFERENCES docs(tenant,id) ON DELETE CASCADE,
 FOREIGN KEY(tenant,login) REFERENCES members(tenant,login));
CREATE TABLE IF NOT EXISTS chunks(
 doc TEXT REFERENCES docs(id) ON DELETE CASCADE, ordinal INTEGER, page INTEGER NOT NULL, passage TEXT NOT NULL,
 embedding VEC_TYPE, PRIMARY KEY(doc,ordinal));
CREATE TABLE IF NOT EXISTS events(
 tenant TEXT, actor TEXT, action TEXT, resource TEXT, happened BIGINT)
"""


def audit(q, user, action, resource):
    q(
        "INSERT INTO events VALUES(?,?,?,?,?)",
        (user["tenant"], user["login"], action, resource, int(time.time())),
    )


def password_hash(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=3, maxmem=67108864
    ).hex()


def provision(db, tenant, login, role, password):
    if (
        role not in ROLES
        or len(password) < 14
        or not tenant.strip()
        or not login.strip()
    ):
        raise ValueError("Use a tenant, login, valid role and at least 14 characters")
    salt = secrets.token_hex(16)
    with db.transaction() as q:
        q(
            "INSERT INTO members VALUES(?,?,?,?,?)",
            (login, tenant, role, salt, password_hash(password, salt)),
        )


def login_user(db, login, password):
    with db.transaction() as q:
        row = q("SELECT * FROM members WHERE login=?", (login,)).fetchone()
        digest = password_hash(password, row["salt"] if row else "00" * 16)
        if not row or not secrets.compare_digest(row["digest"], digest):
            raise HTTPException(401, "Invalid login")
        token = secrets.token_urlsafe(32)
        q("DELETE FROM sessions WHERE expires<=?", (int(time.time()),))
        q(
            "INSERT INTO sessions VALUES(?,?,?)",
            (fingerprint(token), login, int(time.time()) + 3600),
        )
        audit(q, row, "login", "session")
        return dict(token=token, login=login, role=row["role"], tenant=row["tenant"])


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def identity(db, token):
    with db.transaction() as q:
        user = q(
            """SELECT m.login,role,tenant FROM sessions s JOIN members m ON s.login=m.login
                  WHERE s.digest=? AND expires>?""",
            (fingerprint(token), int(time.time())),
        ).fetchone()
        if not user:
            raise HTTPException(401, "Sign in again")
        return dict(user)


def allowed(user):
    return (
        """d.tenant=? AND (d.owner=? OR EXISTS
     (SELECT 1 FROM grants g WHERE g.doc=d.id AND g.login=?)) AND ? <> 'operator'""",
        (user["tenant"], user["login"], user["login"], user["role"]),
    )


def visible(q, user):
    where, args = allowed(user)
    return [
        dict(r)
        for r in q(
            f"""SELECT id,name AS filename, owner,state,pages,length(content) AS size
      FROM docs d WHERE {where} ORDER BY canonical,id""",
            args,
        )
    ]


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("python -m app.store TENANT LOGIN reader|contributor|steward|operator")
    provision(
        Database(), *sys.argv[1:], getpass.getpass("New password (14+ characters): ")
    )
