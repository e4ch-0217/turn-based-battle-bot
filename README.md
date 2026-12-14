# Discord Battle Bot

Discord上でプレイヤー同士がキャラクターを作成し、ターン制で対戦できるBotです（discord.py）。
遊び方は [PLAYER_GUIDE.md](PLAYER_GUIDE.md)、変更履歴は [CHANGELOG.md](CHANGELOG.md) を参照してください。

## 機能（v0.1.0）

- パネルのボタンだけで操作（キャラ作成 / バトル開始）
- キャラ作成（名前・ステータス振り分け・属性・スキル）と、作成後のスキル編集
- 1v1 / 2v2 / 3v3 / 4v4 / 5v5 の対戦（パーティ1・パーティ2）
- 進行方式：同時進行法 / 交互進行法
- 募集メッセージ（参加・取り消し・30分で自動取り消し）
- キャラクターはSQLiteに保存され、再起動後も残ります

## 必要なもの

- Python 3.10 以上
- Discord Bot のトークン（Developer Portal で作成）
- Botをサーバーに招待するとき、スラッシュコマンドと「メッセージの送信」「埋め込みリンク」の権限が必要

## セットアップ（ローカル）

```bash
git clone <このリポジトリ>
cd discord-battle-bot
pip install -r requirements.txt
cp .env.example .env   # Windowsは copy .env.example .env
# .env を開いて DISCORD_TOKEN などを設定
python bot.py
```

## 環境変数（.env）

| 変数名 | 必須 | 内容 |
|---|---|---|
| `DISCORD_TOKEN` | はい | Botのトークン |
| `RECRUIT_CHANNEL_ID` | はい | 募集と対戦を投稿するチャンネルのID |
| `GUILD_ID` | いいえ | 指定すると、そのサーバーにだけ即座にコマンドを同期（開発用） |
| `DB_PATH` | いいえ | SQLiteファイルの場所（既定: `data/battle.db`） |

## 初回のセットアップ手順（Discord側）

1. 募集を投稿したいチャンネルでBotがメッセージを送れることを確認する
2. そのチャンネルで管理者が `/パネル設置` を実行する
3. キャラ作成パネルとバトル開始パネルが設置される

## Pellaでの運用

- 起動コマンドは `python bot.py`
- SQLiteのファイル（既定 `data/battle.db`）を保存するため、再起動後もキャラクターは残ります
- ディスクの永続性は、Pellaの仕様を確認してください（ファイルが消える構成の場合、DBの保存先を変える必要があります）
- `.env` の値はPella側の環境変数として設定し、リポジトリにはコミットしないでください

## テスト

戦闘ロジックはDiscordに依存しないため、ダミーの対戦相手で動作確認できます。

```bash
python tests/test_engine.py
```

## ディレクトリ構成

```
discord-battle-bot/
├── bot.py              # エントリーポイント・パネル・スラッシュコマンド
├── ui_create.py        # キャラクリ（段階式UI）
├── ui_battle.py        # 募集・対戦セットアップ・行動選択・対戦の進行
├── game/
│   ├── data.py         # スキル・属性・定数（仕様の数値はここで調整）
│   ├── engine.py       # 戦闘ロジック（ダメージ計算・状態異常・ターン処理）
│   └── storage.py      # SQLiteへのキャラ保存
├── tests/
│   └── test_engine.py  # 戦闘ロジックの動作確認
├── .env.example
├── requirements.txt
├── PLAYER_GUIDE.md
└── CHANGELOG.md
```

## バランス調整

数値（基準威力・コスト・使用回数・火傷ダメージなど）は `game/data.py` と `game/engine.py` の定数にまとめています。調整はここを変更してください。
