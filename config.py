"""時間と数値の設定。調整はここで行います（文言は messages.py）。"""

VERSION = "0.8.0"                        # Botのバージョン（/バージョン で表示）


# 募集
RECRUIT_TIMEOUT_SEC = 30 * 60            # 募集の期限（30分）

# 入力の制限時間
SIMULTANEOUS_INPUT_SEC = 150             # 同時進行法：全員の入力（2分30秒）
ALTERNATING_INPUT_SEC = 30               # 交互進行法：1キャラの入力（30秒）

# 進行チャンネル
CHANNEL_CLOSE_DELAY_SEC = 180            # 対戦終了後、この秒数で自然に消える

# 戦闘の数値
BURN_DAMAGE = 6                          # 火傷：1スタックあたり毎ラウンドのダメージ
CRIT_MULT = 1.4                          # 物理ダメージ技の基本クリティカル倍率
SHOOT_CRIT_MULT = 3.0                    # 射撃のクリティカル時の威力倍率
STOP_CHANCE = 1 / 8                      # フルパワースラッシュ命中時の硬直確率
PARALYSIS_TURNS = 3                      # 麻痺1回あたりの持続ラウンド
PARALYSIS_CHANCE = 0.5                   # 麻痺で行動できない確率
KNIFE_SLASH_CHANCE = 0.5                 # 隠しナイフの裂傷確率

# 演出ログの待ち時間（秒）
LOG_LINE_DELAY_SEC = 1.5                 # 1行ごとの待ち時間
LOG_ROUND_DELAY_SEC = 2.0                # ターンの区切り（━━ ターン N ━━）のあとの待ち時間
SHEATHE_MULT = 1.3                  # 納刀：次の斬撃の威力倍率（仕様変更で1.5から変更）
