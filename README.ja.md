# pipeline-ue-import-validator

[English](README.md) | 日本語

![CI](https://github.com/nokgc333/pipeline-ue-import-validator/actions/workflows/ci.yml/badge.svg)

Unreal Engineにアセットを取り込む瞬間に1アセットを検査し、規則に違反していれば取り込みを止めて理由を示すツール。
**Unreal Engineの中で動く部分を試したのは、Mac上のUE 5.5.4だけ。まだ確かめていないことは、[検証の結果](docs/ue-check.md)（英語）にある。**

![check-factsで違反の見本を判定した端末の出力。各行に測定値・上限・直し方がある](docs/images/examples.svg)

## 状態

0.5.0はベータ版。検査・設定・メッセージ・コマンドは、Unreal Engineが無くても動く。
エディターの中で動く部分は、UE 5.5.4で取り込みを止められる。Gitでは、提出を止めるのにフックが要る
（下の「コミットの前の検査」）。Perforce、UE 5.4、5.5より新しい版、Windowsは、まだ試していない。
エンジンのソースや文書で読んだだけの事柄は、[設計書](docs/design.md)に一覧がある。

## Unreal Engine無しで試す

前提: [uv](https://docs.astral.sh/uv/)。見本はリポジトリにだけある。

```sh
git clone https://github.com/nokgc333/pipeline-ue-import-validator
cd pipeline-ue-import-validator
uv sync
PIPELINE_INIT_LANG=ja uv run pipeline-ue-import-validator check-facts examples/violations.json --project examples
```

[examples/violations.json](examples/violations.json) に書いたアセットを判定し、終了コード1で終わる。
[examples/passing.json](examples/passing.json) には、合格するアセットがある。
メッセージの言語は、コマンドではシステムの言語、エディターの中ではエディターの言語に従う。`PIPELINE_INIT_LANG` に `en` か `ja` を設定すると選べる。
Windowsでは、先に環境変数 `PIPELINE_INIT_LANG` を `ja` にしてから、最後のコマンドの `uv` 以降を実行する。

自分のプロジェクトで使うには、`uv tool install pipeline-ue-import-validator` で入れる。
下の設定には `pipeline-init` のコマンドも要る。`uv tool install pipeline-init` で入れる。

## 検査

| 規則 | 確かめること |
|------|--------------|
| UIV-N001 | 名前の先頭にある種類の印（`SM_` など） |
| UIV-N002 | 名前に `A-Z a-z 0-9 _` 以外の文字が無いか |
| UIV-S001 | 境界の箱の最も長い辺（センチメートル） |
| UIV-P001 | 三角形の数 |
| UIV-L001 | LODの段数（Naniteのメッシュを除く） |
| UIV-C001 | 単純なコリジョン |
| UIV-M001 | マテリアルの枠の数 |
| UIV-T001 | テクスチャの最も長い辺 |
| UIV-T002 | テクスチャの辺が2の累乗か（既定では警告） |
| UIV-X001 | 理由か承認者が無い例外。効かない（既定では警告） |
| UIV-X002 | 作成後も判定できなかった規則。合格には数えない |

## Unreal Engineの中での動き

働くのは、プラグインを入れ、このツールのパイプラインをInterchangeの全てのパイプラインの並びで最後に置いたときだけ。

- **作成前:** 三角形の数の超過や、名前の使えない文字のように、作成前に確かめられるエラーがある元ファイルからは、アセットを作らない。
  他のファイルは続ける。このツールを入れる前に取り込んだアセットは、再取り込みのとき、この段階を通らない。
- **作成後:** メッシュの大きさ・LOD・コリジョンと、FBXやglTFと一緒に取り込まれるテクスチャの大きさは、作成後にしか分からない。
  そのため、これらのエラーでは取り込みは止まらない。
  エラーを知らせ、何も削除しない。データ検証は、保存時に同じ検査を繰り返し、残っているエラーを知らせる。
  Gitでは、コミットの前にエディターがデータ検証を呼ばないので、下のフックが無いと、そのまま提出できてしまう。
  エンジンの `-run=DataValidation` も、この検査を読み込まずに成功で終わる。
- **名前:** `new_asset = "assign"` のとき、新しいアセットに正しい名前を付ける。例えば `tree_model_v003.fbx` は `SM_tree` になる。
  その名前を別のアセットが使っていれば、再取り込みかもしれない場合を除いて、取り込みを止める。既存のアセットの名前は変えない。
- **自己診断:** `diagnose()` が、検査が働くためにプロジェクトに足りないものを並べる。

結果は、出力ログと `Saved/PipelineReports/ue-import-validator/` に出す。
取り込みに失敗すると、エディター自身が通知を出す。UE 5.5.4のPythonに理由を載せるための機能が見つからなかったので、理由は出力ログに出る。
保存時に見つかったエラーは、メッセージログにも出る。

### 導入

UE 5.4以上が要る。`setup` コマンドは、Mac上のUE 5.5.4で試した。手で設定する手順も同じ版で試し、アセットの作成、
並びの1つへの追加、「デフォルトとして設定」を、日本語表示のエディターで行った。

0.5.0以上を使う。それより前の版には `setup` が無い。0.3.0の自己診断は、UE 5.5では、どの設定でも直せない問題を報告する。

1. [最新のリリース](https://github.com/nokgc333/pipeline-ue-import-validator/releases/latest)から `PipelineUeImportValidator-X.Y.Z.zip` を取得する。必要なものが全て入っている。
2. Unrealのプロジェクトの `Plugins` フォルダに展開する。
3. `uv tool install pipeline-ue-import-validator==X.Y.Z` で、プラグインと同じ版のコマンドを入れる。
   下の「設定」を `pipeline.toml` に書き、エディターを閉じてから、次を実行する。

   ```sh
   pipeline-ue-import-validator setup --project PATH --editor PATH/TO/UnrealEditor-Cmd
   ```

   このままでは、何を変えるかを表示するだけ（エンジン自身が `Config/DefaultEngine.ini` に別の設定を足すことはある。
   これは普段の起動でも起きる）。`--write` を付けると、パイプラインのアセットを作り、
   `Config/DefaultEngine.ini` の全ての並びの最後に置き、自己診断を行う。うまくいかなければ、設定ファイルを元に戻す。
   終わったら、2つのファイルを提出する。

`setup` は、並びが増えたときなど、いつでも実行し直せる。`setup --remove --write` は、全ての並びからパイプラインを外す。
アセットは消さない。エンジンの並びはプロジェクトに写されるので、その後エンジン側で並びが変わっても反映されない。
手で設定した場合も同じ。

#### 手で設定する場合

上の3のコマンドの代わりに、次を行う。`pipeline.toml` の設定は、この場合も要る。

1. エディターを起動する。コンテンツブラウザの「追加」から「交換 > 交換Pythonパイプライン」（英語では *Interchange Python Pipeline*）を選ぶ。
   クラスに `ImportValidatorPipeline` を選び、できたアセットを保存する。
2. プロジェクト設定の「エンジン > 交換」（英語では *Interchange*）で、全ての並びの最後に、そのアセットを足す。
   *Import Content* と *Import Into Level* のどのスタックにも `Pipelines` の並びがあり、`Per Translator Pipelines` の
   項目ごとにもう1つずつある。UE 5.5.4では、合わせて11個になる。
3. 同じ画面の「デフォルトとして設定」を押す。押さないと、変更は自分の分にしか保存されず、自己診断からも見えない。
4. エンジンがFBXの取り込みにInterchangeを使わない場合は、`Config/DefaultEngine.ini` の `[SystemSettings]` に
   `Interchange.FeatureFlags.Import.FBX=1` を足す。UE 5.5.4では既定で使い、UE 5.1では使わない。
5. エディターを再起動し、Pythonのコンソールで次を実行する。全ての行が `OK` で始まればよい。それ以外の行には、直し方が出る。

```python
from pipeline_ue_import_validator.unreal_adapter.diagnosis import diagnose

diagnose()
```

検査を止めるには、環境変数 `PIPELINE_UE_IMPORT_VALIDATOR_DISABLE=1` を付けてエディターを起動する。
プラグインを外すときは、先に全ての並びからアセットを外す（`setup --remove --write` でもよい）。UE 5.1のソースでは、読み込めないパイプラインが並びに残っていると、
取り込みのときにエディターが落ちることがある。

### コミットの前の検査

次のコマンドは、エンジンを画面なしで起動し、コミットする予定のアセットを検査する。エラーが1つでもあれば失敗する。

```sh
pipeline-ue-import-validator check-assets --staged --project PATH --editor PATH/TO/UnrealEditor-Cmd
```

プロジェクトのプラグインと、`uv tool install pipeline-ue-import-validator` で入るコマンドが要る。どちらも0.4.0以上。
コミットのたびに動かすには、
[examples/pre-commit](examples/pre-commit) を `.git/hooks/` に写し、中のパスを書き換える。CIでは、`--staged` の代わりにファイルを指定する。

- 検査できなかったときも、コミットを止める。例えば、エンジンが起動しないとき。
- MacのUE 5.5.4では、端末から11秒かかった。エディターの「コンテンツの送信」も止まったが、70秒かかり、
  理由は画面に出なかった。理由は、`Saved/PipelineReports/ue-import-validator/` の一番新しいファイルにある。
- Gitの `--no-verify` は、全てのフックを飛ばす。それを防ぎたいときは、CIでも検査する。

## 設定

[pipeline-init](https://github.com/nokgc333/pipeline-init) に `--dcc unreal` を付けて、プロジェクトを作る。
既存のプロジェクトでは、`[dcc.unreal]` に `enabled = true` を書き、`pipeline-init init --add-missing` を実行する。
そのうえで、`pipeline.toml` に次の表を足す。設定していない上限は検査せず、名前は `naming` の表があるときだけ検査する。
数字は例であり、推奨値ではない。

```toml
[tool.ue-import-validator]
config_version = "1.0"

[tool.ue-import-validator.naming]
new_asset = "assign"

[tool.ue-import-validator.static_mesh]
max_triangles = 50000
max_material_slots = 4

[tool.ue-import-validator.texture]
max_size = 4096
```

除外・フォルダごとの上限・例外の設定は、[examples/pipeline.toml](examples/pipeline.toml) に例がある。
例外には理由と承認者が要り、期限も付けられる。
`nanite_max_triangles` を設定すると、Naniteのメッシュに別の上限を使う。

| コマンド | 用途 |
|----------|------|
| `pipeline-ue-import-validator config [PATH]` | 有効な設定を表示する |
| `pipeline-ue-import-validator setup --editor PATH [--project PATH] [--write] [--remove] [--timeout SECONDS]` | Unrealのプロジェクトで検査が働くように設定する |
| `pipeline-ue-import-validator check-assets (--staged \| FILE...) --editor PATH [--project PATH] [--timeout SECONDS]` | 保存済みのアセットをUnreal Engineで検査する |
| `pipeline-ue-import-validator check-facts FILE [--project PATH]` | JSONに書いたアセットを判定する |

終了コード: 0 エラーなし、1 停止になったアセットが1つ以上ある、2 使い方の誤り、3 設定の誤り、5 内部エラー、6 `check-assets` で検査できなかったアセットがあるか、`setup` がうまくいかなかった。
警告・判定できない規則・検査していないアセットは、表示したうえで0で終わる。

1.0.0からは、設定・結果・コマンド・終了コードの互換を、1.xの間ずっと保つ。対象は[設計書](docs/design.md#interface-stability-1x)（英語）に一覧がある。
0.xの間は、まだ変わることがある。

## 予定

- UE 5.4、Windows、Perforce、実際の制作データでの検証。

## 設計

対象範囲・構成・インターフェース・分かっている限界は[設計書](docs/design.md)（英語）を、理由は[設計の判断の記録](docs/adr/README.md)（英語）を参照。

## 安全

問題を見つけたら、[SECURITY.md](SECURITY.md)（英語）の方法で知らせてほしい。このツールは間違いを防ぐもので、攻撃は防がない。

## 開発

前提: [uv](https://docs.astral.sh/uv/) と Python 3.11以上。

```sh
uv sync
uv run pytest
uv run ruff check
uv run mypy
```

## ライセンス

[MIT](LICENSE) © 2026 Naoki Kaneko。
