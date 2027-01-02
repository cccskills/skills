# cccskills/skills

[cccskills](https://cccskills.com)（日本語で探せる Agent Skills マーケット）が作っている Agent Skills です。Claude Code・Codex CLI など、Agent Skills に対応したエージェントで使えます。

### セキュリティ

| スキル | できること |
| --- | --- |
| [skill-security-audit](skills/skill-security-audit/SKILL.md) | スキルやエージェント設定（CLAUDE.md・フック・MCP 設定）を、入れる前・開く前に読むだけで検査する。見えない文字の隠し命令・認証情報の持ち出し・リバースシェルなどを見つける |
| [npm-supply-chain-check](skills/npm-supply-chain-check/SKILL.md) | npm のサプライチェーン攻撃への備えを点検する。ロックファイルの全パッケージについて、公開からの日数とインストールスクリプトを調べ、直すべき設定を示す |
| [pc-security-checkup](skills/pc-security-checkup/SKILL.md) | 自分の PC（macOS・Windows・Linux）を読むだけで点検する。不審な自動起動・未署名のプロセス・外部との通信・危険な権限のブラウザ拡張機能・守りの設定の無効化を重さ順に出し、前回から増えたものも示す。定期実行は望んだときだけ設定する |
| [incident-first-response-jp](skills/incident-first-response-jp/SKILL.md) | 情報漏えい・ランサムウェア被害の初動を整理し、個人情報保護委員会への報告の期限と項目、公表文・本人への通知文の下書きを作る |

### 仕事・スキル作り

| スキル | できること |
| --- | --- |
| [skill-md-review](skills/skill-md-review/SKILL.md) | SKILL.md を cccskills の客観評価と同じ 4 項目（指示の明確さ・手順の具体性・安全面・導入のしやすさ）で A/B/C 採点し、直し方を出す |
| [cccskills-find](skills/cccskills-find/SKILL.md) | やりたい作業に合うスキルを cccskills の公開 API で探し、実行スコア・安全面・ライセンスで比べて、入れるコマンドまで案内する |
| [jp-business-mail](skills/jp-business-mail/SKILL.md) | 日本語のビジネスメールを、場面と相手に合わせて書く・直す。敬語の誤りを直した理由も示す |
| [jp-hook-review](skills/jp-hook-review/SKILL.md) | 日本語の見出し・投稿の1行目・メール件名・動画の冒頭・カルーセルの1枚目を5項目で採点し、事実を変えずに直した案を出す。誇張や事実の言い換えは点数と別に止める |

### 創作

| スキル | できること |
| --- | --- |
| [charatone](skills/charatone/SKILL.md) | キャラクターの台詞の「声」を設計・点検する。語尾・一人称・呼び方・相づちを人物ごとに決め、「〜だ。」ばかりの台詞（AI が書いた台本に多い）を直す。話者ごとの語尾の偏りを数える点検スクリプト付き |

### ものづくり

| スキル | できること |
| --- | --- |
| [bambu-first-layer-fix](skills/bambu-first-layer-fix/SKILL.md) | 3Dプリントの1層目が凸凹・ザラザラになる、潰れるとき、Bambu Lab のプリンターで Z の高さがずれたように見えるときに、ノズルが近すぎるのか遠すぎるのかを見分け、清掃から順に直す。必要なら Bambu Studio の 3MF の Z 補正を指定した幅だけ上げた版を別名で作る。それでも直らなければ1層目の流量比も下げる。別の機種向けの 3MF は、先に A1・A1 mini・A2L 用に変換できる。変更がスライス後も残っているかを確かめる |
| [nfc-plate](skills/nfc-plate/SKILL.md) | 絵1枚から、NFCシールを中に埋め込める多色の3Dプリント用プレート（タグ・カード・キーホルダー）の 3MF を作る。絵を白・黒・もう1色に分けて表の面に盛り上げ、タップマークの真下に NFC 用の空間を作り、その高さで印刷を一時停止させる。Bambu Lab A1 / A1 mini の純正設定を入れ、確認図と、ファイル名つきの一覧画像も出す |

## 入れ方

```bash
npx skills add https://github.com/cccskills/skills --skill skill-security-audit
npx skills add https://github.com/cccskills/skills --skill npm-supply-chain-check
npx skills add https://github.com/cccskills/skills --skill pc-security-checkup
npx skills add https://github.com/cccskills/skills --skill incident-first-response-jp
npx skills add https://github.com/cccskills/skills --skill skill-md-review
npx skills add https://github.com/cccskills/skills --skill cccskills-find
npx skills add https://github.com/cccskills/skills --skill jp-business-mail
npx skills add https://github.com/cccskills/skills --skill jp-hook-review
npx skills add https://github.com/cccskills/skills --skill charatone
npx skills add https://github.com/cccskills/skills --skill bambu-first-layer-fix
npx skills add https://github.com/cccskills/skills --skill nfc-plate
```

手で入れるなら、`skills/<name>/` のフォルダを `~/.claude/skills/`（Claude Code）にコピーします。

## 安全面

- `skill-md-review`・`jp-business-mail`・`jp-hook-review`・`incident-first-response-jp` は、外部への送信もコマンドの実行もしません。
- `skill-security-audit` の検査スクリプトは、標準ライブラリだけで動き、対象を読むだけです（実行・送信をしません）。
- `npm-supply-chain-check` の検査スクリプトは、`registry.npmjs.org` からパッケージの公開情報を取得するだけです。インストールやスクリプトの実行はしません。
- `pc-security-checkup` の点検スクリプトは、標準ライブラリだけで動き、OS 標準のコマンドを読み取りの用途で呼ぶだけです（削除・設定の変更・プロセスの停止・送信をしません）。ウイルス対策ソフトの代わりにはなりません。
- `charatone` の点検スクリプトは、標準ライブラリだけで動き、台本ファイルを読むだけです。
- `cccskills-find` は、検索キーワードとスキルの slug だけを `cccskills.com` の公開 API に送ります。スキルを入れるコマンドは、ユーザーが了承してから実行します。
- `bambu-first-layer-fix` のスクリプトは、標準ライブラリだけで動き、通信をしません。元の 3MF は上書きせず、別名のファイルを作ります。上げ幅は 0.2mm まで、1層目の流量比は 0.85 以上 1 未満に制限し、Z を下げる操作はできません。機種の変換では、手元の Bambu Studio に付属する純正プロファイルを読みます（Bambu Studio の起動や書き換えはしません）。
- `nfc-plate` のスクリプトは通信をしません。元の絵は書き換えず、出力先がすでにあれば止まります。`numpy`・`opencv-python-headless`・`shapely`・`trimesh`・`mapbox-earcut`・`pillow` が要ります。機種の設定は、手元の Bambu Studio に付属する純正プロファイルを読んで 3MF に入れます（Bambu Studio の起動や書き換えはしません）。

## リンク

- スキルを探す: https://cccskills.com
- 評価の基準: https://cccskills.com/evaluation
- API・MCP: https://cccskills.com/developers

## ライセンス

MIT

`jp-hook-review` は [nicepkg/ai-workflow](https://github.com/nicepkg/ai-workflow) の hook-stack-evaluator（MIT）を元にしています。詳細は [NOTICE.md](skills/jp-hook-review/NOTICE.md) を見てください。
