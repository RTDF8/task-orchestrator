<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a> · <a href="README.es.md">Español</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center"><img src="assets/flow.svg" width="100%" alt="Task Orchestrator · Codex Skill"></p>

<h1 align="center">Codex 向け Task Orchestrator</h1>

<p align="center">
  <a href="https://github.com/RTDF8/task-orchestrator/actions/workflows/tests.yml"><img src="https://github.com/RTDF8/task-orchestrator/actions/workflows/tests.yml/badge.svg?branch=main" alt="Offline tests"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.11%2B-326891" alt="Python 3.11+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-0BSD-177665" alt="0BSD"></a>
</p>

<p align="center"><strong>判断はメインチャットで行い、メリットのある作業はエージェントに任せます。</strong></p>

<p align="center">
  <a href="https://github.com/RTDF8/task-orchestrator/archive/refs/heads/main.zip"><strong>ZIP をダウンロード</strong></a> ·
  <a href="INSTALL.md">インストール手順</a> ·
  <a href="EXAMPLES.md">サンプルを実行</a> ·
  <a href="task-orchestrator/SKILL.md">スキルの説明を読む</a>
</p>

たとえば、3 件の提案書を確認し、どの案を選ぶべきか意見をまとめるよう Codex に依頼します。メインモデルが評価基準を決め、関連箇所の検索にはローカルツールを使えます。委任するメリットがあれば、コストの低いエージェントが比較に必要な条件を抜き出します。メインモデルが根拠を確認し、回答を作成します。

1 行の修正なら、Codex がその場で直します。

## はじめに

[ZIP をダウンロードして展開](https://github.com/RTDF8/task-orchestrator/archive/refs/heads/main.zip)します。venv と pip を備えた Python 3.11 以降が必要です。推奨は 3.13 です。実行前に[インストーラー](install.py)と[プロファイルに追加されるルール](task-orchestrator/scripts/activate.py)を確認してください。

| OS | 展開したフォルダーでの操作 |
| --- | --- |
| Windows | `Install-Windows.cmd` をダブルクリックするか、`py -3.13 -I -B install.py` を実行します |
| macOS / Linux | `python3 -I -B install.py` を実行します |

既定の設定でインストーラーを実行すると、スキルが追加され、分離された Python 環境にオプションの読み取り用ライブラリがインストールされます。既存の指示ファイルはバックアップされ、その後 Codex のプロファイルにマーカー付きのルールが追加されます。空でない `AGENTS.override.md` があればそれを使い、それ以外の場合は `AGENTS.md` を使います。このルールは**そのプロファイル内の全プロジェクト**に適用されます。チャットでは選択済みのモデルが引き続き使われます。

Codex で新しいチャットを開き、スキル名を指定せずに次の依頼を試してください。

> このリポジトリのインストール手順を確認してください。インストーラーの動作と照らし合わせ、一致しない点を列挙して、修正案を 1 段落で書いてください。ファイルはそのままにしてください。

アクティビティの記録で `task-orchestrator/SKILL.md` を探してください。このルールにより、Codex は複数の手順があるタスクでスキルを読み込みます。エージェントの起動は任意です。明示的に呼び出すには、プロンプトの先頭に `$task-orchestrator` を付けます。スキルが検出されない場合は Codex を再起動してください。

## 委任する作業の選び方

| 依頼 | メインチャットが担当する作業 | 他のエージェントやツールに任せられる作業 |
| --- | --- | --- |
| 誤字を直す | 修正のすべて | なし |
| 断続的に発生する不具合を調べる | 仮説を立て、修正し、回帰がないか確認する | ローカルログを検索し、問題の再現条件を特定する |
| 取引先候補を比較する | 評価基準を決め、長所と短所を比較して判断する | 日付、価格、除外事項を出典付きで抜き出す |
| エクスポートしたデータを照合する | 集計のグループ分けを決め、例外を確認する | ローカルスクリプトで全行を集計する |

スキルは利用可能なモデルと推論レベルを確認します。タスクの難易度、誤りの影響、キャッシュ済み入力、出力、コンテキストの引き継ぎ、再試行を考慮します。最終確認はメインチャットで行います。エージェントを使わないよう頼んだり、特定のモデルを指定したりできます。利用できる設定はクライアントとプロファイルによって異なります。

## 委任するとコストを抑えられるのはどんなときか

再現できる 2 つの例で、同じ組み合わせのモデルと同じ引き継ぎコストを使っています。数値が小さいほど低コストです。

| 例 | メインモデルのみ | エージェントを使用 | 見積もりが低い方 |
| --- | ---: | ---: | --- |
| 小さな修正 | **0.2600** | 0.9972 | メインモデル |
| 大量の情報を抽出 | 11.3900 | **5.8169** | エージェント |

数値は 2026-12-25 時点の[同梱レート](task-orchestrator/scripts/standard.json)でシミュレーションした **Codex Standard クレジット**です。実際のトークン使用量、結果の品質、アカウントの利用上限、請求額は異なる場合があります。計算ツールはキャッシュミスをシミュレーションできます。実際にキャッシュが使われるかどうかは実行時に決まります。[両方の見積もりを再現](EXAMPLES.md)するか、[現在の料金](https://learn.chatgpt.com/docs/pricing)を確認してください。

## インストールと利用のオプション

- **プロファイルへの変更を省く。** `--no-global-rule` を使います。インストーラーが追加したルールを削除するには、`--remove-rule` を付けてインストーラーを実行します。スキルは引き続き利用できます。
- **オフラインでインストールする。** `--core-only` を使うと、オプションのライブラリのインストールを省けます。プロファイルのルールは既定で追加されます。不要なら追加を無効にできます。
- **組み込みのスキルインストーラーを使う。** [スキルフォルダー](task-orchestrator)だけをコピーします。プロファイルのルールを別途追加する場合は、[有効化の手順](INSTALL.md#skill-only)に従ってください。
- **データ転送を抑える。** 文書の検索とスプレッドシートの集計はローカルで行います。料金を取得するリクエストには、タスクの内容は含まれません。プロンプトや共有した抜粋は、アカウント設定に従って Codex が処理します。チャットの監査は依頼された場合にのみ実行します。

[インストールと削除](INSTALL.md) · [ローカルツール](task-orchestrator/references/tools.md) · [確認用チェックリスト](task-orchestrator/references/checks.md) · [オフラインテスト](tests)

## ライセンス

[BSD Zero Clause (0BSD)](LICENSE) · 商用利用を含むあらゆる目的で、このプロジェクトを利用、変更、再配布できます。著作者の表示は任意です。依存ライブラリにはそれぞれのライセンスが適用されます。
