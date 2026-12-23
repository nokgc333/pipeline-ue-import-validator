# pipeline-ue-import-validator

[English](README.md) | 日本語

![CI](https://github.com/nokgc333/pipeline-ue-import-validator/actions/workflows/ci.yml/badge.svg)

Unreal Engineにアセットを取り込む瞬間に1アセットを検査し、規則に違反していれば取り込みを止めて理由を示すツールです。

## 状態

プレアルファ。リポジトリの土台のみで、利用できる機能はまだない。
現在のパッケージは `__version__` のみを公開する。

**Unreal Engine 5.4以上では、まだ何も検証していない。**
エンジンのソースや文書で読んだだけの事柄は、[設計書](docs/design.md)に一覧がある。

## 予定する機能

- 7種類の検査: 命名・スケール・三角形の数・LOD・コリジョン・テクスチャの大きさ・マテリアルの枠の数。
- 作成前の停止: エラーのある元ファイルからは、アセットを作らない。
- 作成後の検査: 残ったエラーは保存時に知らせ、エディターからの提出を不合格にする。
- 分かりやすい理由: 測定値・上限・直し方を、英語か日本語で示す。
- 共通の規則: 上限は [pipeline-init](https://github.com/nokgc333/pipeline-init) が作る `pipeline.toml` から読む。
- エンジンに依存しない中核: Unreal Engineが無くても、検査を動かしてテストできる。

## 設計

対象範囲・構成・予定するインターフェースは[設計書](docs/design.md)（英語）を参照。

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
