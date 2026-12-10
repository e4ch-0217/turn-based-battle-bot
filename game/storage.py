"""キャラクター・サーバー設定のSQLite保存"""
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
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS guild_settings ("
            " guild_id INTEGER PRIMARY KEY,"
            " recruit_channel_id INTEGER NOT NULL)"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS setup_notices ("
            " guild_id INTEGER PRIMARY KEY)"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS match_results ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " guild_id INTEGER NOT NULL,"
            " mode TEXT NOT NULL,"
            " winner INTEGER,"
            " reason TEXT,"
            " turns INTEGER,"
            " ended_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS match_members ("
            " match_id INTEGER NOT NULL,"
            " char_id INTEGER NOT NULL,"
            " owner_id INTEGER NOT NULL,"
            " team INTEGER NOT NULL,"
            " left_match INTEGER NOT NULL,"
            " hp_end INTEGER NOT NULL,"
            " hp_max INTEGER NOT NULL,"
            " PRIMARY KEY (match_id, char_id))"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS user_channels ("
            " guild_id INTEGER NOT NULL,"
            " user_id INTEGER NOT NULL,"
            " channel_id INTEGER NOT NULL,"
            " PRIMARY KEY (guild_id, user_id))"
        )
        self.conn.commit()

    # ---------- キャラ ----------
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

    # ---------- サーバー設定 ----------
    def set_recruit_channel(self, guild_id: int, channel_id: int):
        self.conn.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, recruit_channel_id) VALUES (?, ?)",
            (guild_id, channel_id),
        )
        # 設定できたので、未設定の案内の記録は消す
        self.conn.execute("DELETE FROM setup_notices WHERE guild_id = ?", (guild_id,))
        self.conn.commit()

    def is_notified(self, guild_id: int) -> bool:
        row = self.conn.execute("SELECT 1 FROM setup_notices WHERE guild_id = ?", (guild_id,)).fetchone()
        return row is not None

    def mark_notified(self, guild_id: int):
        self.conn.execute("INSERT OR IGNORE INTO setup_notices (guild_id) VALUES (?)", (guild_id,))
        self.conn.commit()

    def get_recruit_channel(self, guild_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT recruit_channel_id FROM guild_settings WHERE guild_id = ?", (guild_id,)
        ).fetchone()
        return row[0] if row else None

    # ---------- 本人専用チャンネル ----------
    def get_user_channel(self, guild_id: int, user_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT channel_id FROM user_channels WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ).fetchone()
        return row[0] if row else None

    def set_user_channel(self, guild_id: int, user_id: int, channel_id: int):
        self.conn.execute(
            "INSERT OR REPLACE INTO user_channels (guild_id, user_id, channel_id) VALUES (?, ?, ?)",
            (guild_id, user_id, channel_id),
        )
        self.conn.commit()

    def delete_owned(self, cid: int, owner_id: int) -> bool:
        """持ち主が一致するときだけ削除する。消えたら True"""
        cur = self.conn.execute("DELETE FROM characters WHERE id = ? AND owner_id = ?", (cid, owner_id))
        self.conn.commit()
        return cur.rowcount > 0

    # ---------- 試合結果・集計 ----------
    def record_match(self, guild_id: int, mode: str, winner, reason: str, turns: int, members: list):
        cur = self.conn.execute(
            "INSERT INTO match_results (guild_id, mode, winner, reason, turns) VALUES (?, ?, ?, ?, ?)",
            (guild_id, mode, winner, reason, turns),
        )
        mid = cur.lastrowid
        for m in members:
            self.conn.execute(
                "INSERT INTO match_members (match_id, char_id, owner_id, team, left_match, hp_end, hp_max)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (mid, m["char_id"], m["owner_id"], m["team"], int(m["left"]), m["hp_end"], m["hp_max"]),
            )
        self.conn.commit()

    def ranking(self, guild_id: int, min_games: int) -> list:
        """(char_id, 試合数, 勝ち数) の一覧。勝率の高い順"""
        rows = self.conn.execute(
            "SELECT m.char_id, COUNT(*) AS total,"
            " SUM(CASE WHEN r.winner = m.team THEN 1 ELSE 0 END) AS wins"
            " FROM match_members m JOIN match_results r ON r.id = m.match_id"
            " WHERE r.guild_id = ?"
            " GROUP BY m.char_id HAVING total >= ?"
            " ORDER BY (wins * 1.0 / total) DESC, total DESC LIMIT 20",
            (guild_id, min_games),
        ).fetchall()
        return rows

    def list_all(self) -> list:
        """(char_id, owner_id, data) をすべて返す（管理者用）"""
        rows = self.conn.execute("SELECT id, owner_id, data FROM characters ORDER BY id").fetchall()
        return [(cid, owner, json.loads(d)) for cid, owner, d in rows]
