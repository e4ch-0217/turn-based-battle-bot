"""すべての文言をここで管理します。
{名前} の部分は実行時に置き換わります。
SKILL_TEXT に技名を書くと、その技だけ文章が変わります（書いた項目だけ差し替え）。
"""

# 共通の文章
DEFAULT = {
    # 対戦の流れ
    "round_header": "━━ ターン {turn} ━━",
    "use": "⚔ {user} の「{skill}」！",
    "hit": "→ {target} に {damage} ダメージ（残HP {hp}）",
    "crit": "💥 クリティカル！",
    "tekkeki": "🛡 {target} は鉄壁で耐えた",
    "miss_target": "{user} の「{skill}」は対象がいないため不発",
    "cannot_use": "{user} は「{skill}」を使えない",
    "extra_action": "🌪 {user} は追加行動！",
    "no_input": "{user} は時間内に行動を選ばなかった（不発）",

    # 行動できない状態
    "skip_sleep": "💤 {user} は眠っています",
    "skip_stun": "⛔ {user} は硬直で動けません",
    "skip_paralysis": "⚡ {user} は麻痺で動けません",
    "burn_tick": "🔥 {user} は火傷で {damage} ダメージ（残HP {hp}）",

    # 状態異常・効果の付与
    "apply_burn": "…{target} は火傷（Burn）",
    "apply_sleep": "…{target} は眠ってしまった",
    "apply_paralysis": "…{target} は麻痺（Paralysis）",
    "apply_stun": "…{target} は硬直（Stun）",
    "apply_slash": "…{target} は裂傷（Slash）",
    "slash_failed": "…裂傷は付かなかった",
    "stop_hit": "…{target} は硬直した！",
    "threat_gain": "…{user} は脅威の命中率を獲得（現在 {stack} 重ね）",
    "extra_gain": "…{user} は追加行動を得た",
    "tekkeki_gain": "…{user} に鉄壁を付与",
    "cleanse": "…{target} の状態異常を解除",
    "cleanse_all": "…味方全員に浄化の効果",
    "sheathe_gain": "…次の斬撃の威力が1.5倍になる",
    "charge": "🦵 {user} は助走をつけた（このターンは攻撃しない）",

    # 退場・終了
    "leave_done": "🚪 {user} が退場しました",
    "result_win": "🏆 {team} の勝利！（{reason}）",
    "result_draw": "🤝 引き分け（{reason}）",
    "battle_start": "⚔ 対戦開始！（{mode}）",

    # 埋め込み・ボタン
    "prompt_title": "━━ ターン {turn}（{mode}）━━",
    "prompt_prev_title": "前ターン",
    "prompt_status_title": "状態",
    "prompt_done": "✅ 受付終了",
    "btn_act": "行動を選ぶ",
    "btn_leave": "退出",
    "leave_confirm": "本当に試合から退出しますか？",
    "btn_leave_yes": "はい、退出します",
    "btn_leave_no": "やめる",

    # 進行チャンネル
    "channel_close_notice": "このチャンネルは{seconds}秒後に消えます",
    "btn_close_now": "今すぐ閉じる",
    "channel_closed": "このチャンネルは閉じられました",
    "channel_fallback": "⚠ 進行チャンネルを作れなかったため、この募集チャンネルで進行します",
}

# 技ごとの上書き（書いた項目だけ差し替わる）
SKILL_TEXT = {
    "フルパワースラッシュ": {
        "use": "⚔ {user} 全身全霊の「{skill}」！！！",
        "crit": "💥 会心の一撃！！",
    },
    "ジャブ": {
        "use": "👊 {user} は軽やかに「{skill}」",
    },
    "浄化": {
        "use": "✨ {user} は「{skill}」で清めの光を放った",
    },
    "夢魔": {
        "use": "🌙 {user} は「{skill}」で敵を夢へ誘う…",
    },
}


def text(key: str, skill: str | None = None, **values) -> str:
    """文言を取り出して差し込みを行う。技の上書きがあればそちらを使う。"""
    template = DEFAULT[key]
    if skill and key in SKILL_TEXT.get(skill, {}):
        template = SKILL_TEXT[skill][key]
    return template.format(skill=skill or "", **values)
