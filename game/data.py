"""スキル・属性・定数（仕様書 v2.3）。数値はすべて調整用の仮値です。"""
from dataclasses import dataclass

# ---------- 属性 ----------
MAGIC_ELEMENTS = ["火", "水", "木", "風", "土", "雷"]          # 基礎魔法スキル
PHYS_ELEMENTS = ["打撃", "斬撃", "射撃"]                       # 物理スキル
SPECIAL_ELEMENTS = ["祝福", "呪怨", "吸収"]                            # 特殊魔法スキル（変わり種）
ALL_ELEMENTS = MAGIC_ELEMENTS + PHYS_ELEMENTS                  # 得意・苦手・弱点・耐性の候補（9）
ELEMENT_CHOICES = MAGIC_ELEMENTS + PHYS_ELEMENTS + SPECIAL_ELEMENTS

# ---------- ステータス ----------
STAT_KEYS = ["HP", "STR", "VIT", "MAT", "MDF", "AGI", "DEX", "LUK", "INT"]
STAT_LABELS = {
    "HP": "HP（体力）",
    "STR": "STR（物理攻撃）",
    "VIT": "VIT（物理防御）",
    "MAT": "MAT（特殊攻撃）",
    "MDF": "MDF（特殊防御）",
    "AGI": "AGI（素早さ）",
    "DEX": "DEX（クリティカル率）",
    "LUK": "LUK（未実装）",
    "INT": "INT（コスト上限）",
}
STAT_INIT = {k: 10 for k in STAT_KEYS}
STAT_INIT["HP"] = 24            # HPステータス初期値 → 実数値120（HP = ステータス × 5）
STAT_BONUS_MAX = 10             # 初期値から+10まで
HP_BASE_BONUS = 30              # 基本HP（全キャラ共通の上乗せ）


def hp_of(stats: dict) -> int:
    """実数のHP：HPステータス × 5 ＋ 基本HP"""
    return stats["HP"] * 5 + HP_BASE_BONUS
POINT_POOL = 30                 # 振り分け合計ポイント
MAX_SKILLS = 5                  # スキル構成の上限数

# ---------- 段階・数値 ----------
TIERS_SINGLE = ["極小", "小", "中", "大", "特大", "究極"]
TIERS_MULTI = ["極小", "小", "中", "大"]
POWER_SINGLE = {"極小": 14, "小": 24, "中": 34, "大": 48, "特大": 72, "究極": 95}
POWER_MULTI = {"極小": 9, "小": 17, "中": 24, "大": 35}
COST_SINGLE = {"極小": 1, "小": 2, "中": 3, "大": 5, "特大": 7, "究極": 10}
COST_MULTI = {"極小": 1, "小": 3, "中": 4, "大": 6}
USES_SINGLE = {"極小": None, "小": 4, "中": 4, "大": 4, "特大": 2, "究極": 1}   # None = 無制限
USES_MULTI = {"極小": 5, "小": 3, "中": 3, "大": 3}

# 魔法名：属性 -> (単体6段階, 全体4段階)
MAGIC_NAMES = {
    "火": (["エンバーフレイム", "スコーチフレイム", "フレアフレイム", "ブレイズフレイム", "プロミネンス", "ムスペルヘイム"],
           ["プチファイア", "ファイア", "ミドファイア", "ダイファイア"]),
    "水": (["ドロップストリーム", "リップルストリーム", "サージストリーム", "タイダルストリーム", "ハイドロブラスト", "オケアノス"],
           ["プチウェーブ", "ウェーブ", "ミドウェーブ", "ダイウェーブ"]),
    "木": (["シードソーン", "ブランチソーン", "ヴァインソーン", "フォレストソーン", "エルダーランス", "ユグドラシル"],
           ["プチブルーム", "ブルーム", "ミドブルーム", "ダイブルーム"]),
    "風": (["ブリーズゲイル", "ガストゲイル", "スクォールゲイル", "テンペストゲイル", "トルネード", "ゼフィロス"],
           ["プチウィンド", "ウィンド", "ミドウィンド", "ダイウィンド"]),
    "土": (["ペブルロック", "ストーンロック", "ボルダーロック", "クラッグロック", "メテオ", "ガイア"],
           ["プチアース", "アース", "ミドアース", "ダイアース"]),
    "雷": (["ショックスパーク", "フラッシュスパーク", "アークスパーク", "プラズマスパーク", "ライトニング", "トールハンマー"],
           ["プチサンダー", "サンダー", "ミドサンダー", "ダイサンダー"]),
}

SCOPE_TEXT = {"enemy_one": "単体", "enemy_all": "全体", "ally_one": "味方単体", "ally_all": "味方全体", "ally_dead_one": "味方単体（戦闘不能）", "self": "自分", "none": ""}
ACTION_TEXT = {"enemy_one": "単体攻撃", "enemy_all": "全体攻撃", "ally_one": "味方単体補助", "ally_all": "味方全体補助", "ally_dead_one": "味方単体蘇生", "self": "自分補助", "none": ""}


@dataclass(frozen=True)
class Skill:
    name: str
    kind: str            # "magic" / "phys" / "special"
    element: str
    tier: str            # 段階（特殊魔法・ダメージゼロ技は ""）
    scope: str           # "enemy_one" / "enemy_all" / "ally_one" / "self"
    cost: int
    uses: object         # int または None（無制限）
    power: int = 0       # 基準威力（0ならダメージなし）
    hits: int = 1        # 1回の使用で与える回数
    flags: frozenset = frozenset()

    def describe(self, cost: int | None = None) -> str:
        """例：究極ダメージ・単体攻撃・デッキコスト10・1回使用可能"""
        action = ACTION_TEXT[self.scope]
        if self.tier and self.power > 0:
            head = f"{self.tier}ダメージ・"
        elif self.tier:
            head = f"{self.tier}・"
        else:
            head = ""
        uses = "無制限使用可能" if self.uses is None else f"{self.uses}回使用可能"
        return f"{head}{action}・デッキコスト{self.cost if cost is None else cost}・{uses}"


def _build_skills() -> dict:
    out = {}

    def add(s: Skill):
        out[s.name] = s

    # 基礎魔法
    for el, (singles, multis) in MAGIC_NAMES.items():
        for tier, name in zip(TIERS_SINGLE, singles):
            add(Skill(name, "magic", el, tier, "enemy_one",
                      COST_SINGLE[tier], USES_SINGLE[tier], POWER_SINGLE[tier]))
        for tier, name in zip(TIERS_MULTI, multis):
            add(Skill(name, "magic", el, tier, "enemy_all",
                      COST_MULTI[tier], USES_MULTI[tier], POWER_MULTI[tier]))

    F = frozenset
    # 物理（打撃）
    add(Skill("飛び蹴り", "phys", "打撃", "中", "enemy_one", 5, 3, POWER_SINGLE["中"],
              flags=F({"charge"})))
    add(Skill("スタンタップ", "phys", "打撃", "極小", "enemy_one", 5, None, POWER_SINGLE["極小"],
              flags=F({"dash50"})))
    add(Skill("ダブルパンチ", "phys", "打撃", "極小", "enemy_one", 2, 2, POWER_SINGLE["極小"], hits=2))
    add(Skill("ジャブ", "phys", "打撃", "極小", "enemy_one", 1, 10, POWER_SINGLE["極小"]))
    # 物理（射撃）
    add(Skill("拡散弾オーバードロー", "phys", "射撃", "小", "enemy_all", 1, 2, POWER_MULTI["小"]))
    add(Skill("拡散弾", "phys", "射撃", "極小", "enemy_all", 4, 4, POWER_MULTI["極小"], flags=F({"half"})))
    add(Skill("通常弾二連撃ち", "phys", "射撃", "極小", "enemy_one", 3, 5, POWER_SINGLE["極小"] // 2,
              hits=2))
    add(Skill("通常弾", "phys", "射撃", "極小", "enemy_one", 1, None, POWER_SINGLE["極小"]))
    # 物理（斬撃）
    add(Skill("隠しナイフ", "phys", "斬撃", "", "enemy_one", 0, None, 0, flags=F({"knife"})))
    add(Skill("パワースラッシュ", "phys", "斬撃", "中", "enemy_one", 2, 5, POWER_SINGLE["中"]))
    add(Skill("フルパワースラッシュ", "phys", "斬撃", "大", "enemy_one", 4, 1, POWER_SINGLE["大"],
              flags=F({"stop_chance"})))
    add(Skill("納刀", "phys", "斬撃", "", "self", 4, 3, 0, flags=F({"sheathe"})))

    # 特殊魔法（祝福・呪怨）
    add(Skill("浄化", "special", "祝福", "", "ally_all", 3, 2))
    add(Skill("守護", "special", "祝福", "", "self", 4, 3))
    add(Skill("ディバイン・シールド", "special", "祝福", "", "self", 5, 2, flags=F({"reflect"})))
    add(Skill("夢魔", "special", "呪怨", "", "enemy_one", 5, 2))
    # 挑発・足枷・背信・鈍足（仕様 0.8.0）
    add(Skill("ビーコンレイ", "special", "祝福", "", "ally_one", 3, 5))
    add(Skill("トラバサミ", "special", "呪怨", "", "enemy_one", 3, 3))
    add(Skill("群衆縛鎖", "special", "呪怨", "", "enemy_all", 5, 1))
    add(Skill("教唆", "special", "呪怨", "", "enemy_one", 0, 1))
    add(Skill("泥沼", "special", "呪怨", "", "enemy_one", 3, 4))
    # 祝福（仕様：全部）。リザレクションフィールド・サンクチュアリは使徒・呪縛のため未実装
    add(Skill("ディバインフィールド", "special", "祝福", "", "ally_all", 10, 1))
    add(Skill("ホーリーヘイスト", "special", "祝福", "", "ally_one", 2, 3))
    add(Skill("セラフィックヘイスト", "special", "祝福", "", "ally_all", 5, 3))
    add(Skill("ホーリーブレス", "special", "祝福", "", "ally_one", 3, 4))
    add(Skill("セラフィックブレス", "special", "祝福", "", "ally_one", 6, 2))
    add(Skill("ホーリーブレッシング", "special", "祝福", "", "ally_all", 5, 2))
    add(Skill("セラフィックブレッシング", "special", "祝福", "", "ally_all", 7, 2))
    add(Skill("ホーリーリザレクション", "special", "祝福", "", "ally_dead_one", 4, 2))
    add(Skill("セラフィックリザレクション", "special", "祝福", "", "ally_dead_one", 6, 1))
    add(Skill("リジェネフィールド", "special", "祝福", "", "ally_all", 4, 3))
    # 祝福（1.0.1）
    add(Skill("フェアリーソング", "special", "祝福", "", "enemy_all", 4, 2, flags=F({"dispel_enemy"})))
    add(Skill("リザレクションフィールド", "special", "祝福", "", "ally_all", 12, 1, flags=F({"apostle", "revive_team"})))
    add(Skill("サンクチュアリ", "special", "祝福", "", "ally_all", 12, 1, flags=F({"apostle", "sanctuary"})))
    # 呪怨（呪縛・睡魔）
    add(Skill("睡魔", "special", "呪怨", "", "enemy_one", 3, 3))
    add(Skill("共鳴", "special", "呪怨", "", "enemy_one", 5, 1))
    add(Skill("儀式中断", "special", "呪怨", "", "self", 1, None))
    # 物理（先制フェーズ・打撃の強化）
    add(Skill("カウンター", "phys", "斬撃", "", "self", 2, 3, flags=F({"counter"})))
    add(Skill("シャドーボクシング", "phys", "打撃", "", "self", 3, 4, flags=F({"shadow"})))
    # 吸収（特殊魔法）：与えたダメージの25%を回復（クリティカル時200%）
    add(Skill("極小アブソーブ", "special", "吸収", "極小", "enemy_one", 3, None, POWER_SINGLE["極小"], flags=F({"absorb"})))
    add(Skill("メガアブソーブ", "special", "吸収", "小", "enemy_one", 4, 4, POWER_SINGLE["小"], flags=F({"absorb"})))
    add(Skill("ギガアブソーブ", "special", "吸収", "中", "enemy_one", 6, 4, POWER_SINGLE["中"], flags=F({"absorb"})))
    add(Skill("テラアブソーブ", "special", "吸収", "大", "enemy_one", 7, 4, POWER_SINGLE["大"], flags=F({"absorb"})))
    return out


SKILLS = _build_skills()


def skills_of_element(element: str) -> list:
    return [s for s in SKILLS.values() if s.element == element]


def cost_cap(int_value: int) -> int:
    """INT初期値10でコスト上限8、2ptごとに+1（INT20で13）"""
    return 8 + max(0, int_value - 10) // 2
