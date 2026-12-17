# Markdown Convert

Markdown ファイル群を Docker コンテナ上で美しい PDF（表紙・目次・ページ番号・しおり・Mermaid / PlantUML・日本語組版・OKF 対応）またはモダンな HTML ダッシュボード（既存 PowerShell 版）へ変換するツール群です。

## Quick Reference

```bash
# 例: 推奨の案 A (軽量 Python + Kroki) で sample/*.md をファイル毎に PDF 変換
cd variants/a-python-kroki
mkdir -p output
docker compose build
docker compose run --rm converter
docker compose down
```

## Env

- **必須ツール**: Docker / Docker Compose v2
- **対応入力**:
  - 標準 Markdown / GFM（テーブル・タスクリスト・シンタックスハイライト・ローカル画像）
  - **OKF (Open Knowledge Format)**: YAML Front Matter 寛容消費・メタ情報ボックス・`[[wiki-link]]`
  - **図表**: Mermaid（Flowchart / Sequence / Class / State / ER / Gantt / GitGraph / Pie）、PlantUML（UseCase / Class / Sequence / Activity / State / Deployment / MindMap / WBS）
- **生成成果物パス**: `variants/<variant>/output/*.pdf`（デフォルトで `.md` ごとに `<stem>.pdf` を生成）
- **レガシー環境**: 既存の HTML ダッシュボード変換版（[convert.ps1](convert.ps1) / [convert_oss.ps1](convert_oss.ps1)）は Windows PowerShell 環境で動作します。

## Usage

比較検証用に 3 つの Docker Compose 構成を `variants/` 配下に同梱しています。

- **案 A（推奨・最軽量/最速）**: `variants/a-python-kroki/` — Python + WeasyPrint + Kroki
- **案 B（MkDocs 活用）**: `variants/b-mkdocs-kroki/` — Material for MkDocs + `mkdocs-to-pdf` + Kroki
- **案 C（単一コンテナ完結）**: `variants/c-single-container/` — 1 コンテナ内に `plantuml.jar` + `mermaid-cli` + WeasyPrint を同梱

```bash
# 複数 Markdown を 1 つの PDF に結合出力する拡張モード（全案共通）
docker compose run --rm -e CONVERT_MODE=merge -e MERGED_NAME=combined.pdf converter

# 表紙・目次を省略したい場合
docker compose run --rm -e INCLUDE_COVER=false -e INCLUDE_TOC=false converter

# 特定ファイルのみ指定して変換
docker compose run --rm converter architecture_diagrams.md okf_knowledge_sample.md
```

Jenkins（`agent { docker { ... } }`）から外部リポジトリを clone して PDF 化する場合は、ルートの [Jenkinsfile](Jenkinsfile)（案 A ベース）または各構成の `variants/*/Jenkinsfile` を参照してください。

## Design

```mermaid
flowchart LR
    MD["Markdown (.md / OKF)"] --> PARSE["前処理・メタ抽出 (Front Matter / Wikiリンク)"]
    PARSE --> DIAG["図表レンダリング (Kroki または ローカル CLI)"]
    PARSE --> HTML["HTML / CSS Paged Media 統合 (表紙 + 目次 + 本文)"]
    DIAG --> HTML
    HTML --> PDF["WeasyPrint PDF 生成 (A4 / しおり / ページ番号)"]
```

- **案 A (`variants/a-python-kroki/`)**: 最小自作 HTML/CSS パイプラインと常駐 Kroki を分離し、`converter` 433 MB・ビルド 13.2 秒・全 5 ファイル 7.82 秒を実現。
- **案 B (`variants/b-mkdocs-kroki/`)**: Material for MkDocs とプラグイン群を活用。全図表ベクター SVG 出力が可能（`hooks.py` による SVG 補正あり）。
- **案 C (`variants/c-single-container/`)**: Kroki 不要の 1 コンテナ完結（2.83 GB）。CI や単体配布に好適。
- **案 D / 案 E（Zensical 移行前提の設計案）**: Material for MkDocs からの Zensical 移行を見据えた構成（`zensical` + `mkdocs-exporter` の案 D、Web 用 Zensical + PDF 用 案 A 役割分離の案 E）も [全体設計書](docs/design.md) にて比較整理しています。

## Docs

| ドキュメント                       | 内容                                                                         |
| :--------------------------------- | :--------------------------------------------------------------------------- |
| [要求仕様書](docs/requirements.md) | 機能要件・非機能要件・全 5 案（A〜E）のアーキテクチャ選択肢・受け入れ基準    |
| [全体設計書](docs/design.md)       | 共通仕様・案 A/B/C の詳細設計・Zensical 移行案（D/E）・全 5 案比較マトリクス |
