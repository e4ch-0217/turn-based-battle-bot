"""キャラクターのSQLite保存"""
import json
import os
import sqlite3


class Storage:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS characters ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " owner_id INTEGER NOT NULL,"
            " data TEXT NOT NULL)"
        )
        self.conn.commit()

    def create(self, owner_id: int, data: dict) -> int:
        cur = self.conn.execute(
            "INSERT INTO characters (owner_id, data) VALUES (?, ?)",
            (owner_id, json.dumps(data, ensure_ascii=False)),
        )
        self.conn.commit()
        return cur.lastrowid

    def update(self, cid: int, data: dict):
        self.conn.execute(
            "UPDATE characters SET data = ? WHERE id = ?",
            (json.dumps(data, ensure_ascii=False), cid),
        )
        self.conn.commit()

    def get(self, cid: int):
        """(owner_id, data) を返す。存在しなければ None"""
        row = self.conn.execute("SELECT owner_id, data FROM characters WHERE id = ?", (cid,)).fetchone()
        if row is None:
            return None
        return row[0], json.loads(row[1])

    def get_owned(self, cid: int, owner_id: int):
        """持ち主が一致するときだけデータを返す。違えば None"""
        found = self.get(cid)
        if found is None or found[0] != owner_id:
            return None
        return found[1]

    def list_by_owner(self, owner_id: int) -> list:
        rows = self.conn.execute(
            "SELECT id, data FROM characters WHERE owner_id = ? ORDER BY id", (owner_id,)
        ).fetchall()
        return [(cid, json.loads(d)) for cid, d in rows]
