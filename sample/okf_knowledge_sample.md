---
type: concept
title: OKF（Open Knowledge Format）ナレッジ管理ガイド
description: AIエージェントと人間の双方が扱える Markdown + YAML Front Matter 標準仕様の PDF 変換検証サンプル
status: verified
lifecycle: active
tags:
  - okf
  - knowledge-management
  - markdown
  - ai-agent
generated:
  at: 2026-12-16T09:00:00Z
  by: architecture-team
sources:
  - https://github.com/GoogleCloudPlatform/knowledge-catalog
  - docs/requirements.md
owner_team: platform-engineering
review_cycle_days: 90
---

# OKF（Open Knowledge Format）ナレッジ管理ガイド

本ドキュメントは **OKF（Open Knowledge Format）** に準拠した Markdown ファイルを PDF 変換した際の挙動（Front Matter 解析、寛容な消費モデル、Wiki リンク変換、未解決リンク耐性）を検証するためのサンプルである。

## 1. OKF の基本構造

OKF では、1 ファイル = 1 コンセプト（Concept）としてナレッジを記述し、ディレクトリ全体を Knowledge Bundle として管理する。

- 必須 Front Matter フィールドは原則 `type` のみ（本ファイルでは `type: concept`）
- `description`, `tags`, `generated`, `sources`, `status` などの信頼性シグナルを付与可能
- **寛容な消費モデル（Forgiving Consumer）**: 未知フィールド（例: `owner_team`, `review_cycle_days`）や未解決リンクが存在してもエラーで中断せず処理できる

## 2. クロスリンクと Wiki リンクの検証

OKF ドキュメントでは、通常の相対 Markdown リンクおよび Obsidian 互換の Wiki リンクが併用されることがある。

- 標準相対リンク（存在ファイル）: [総合 UML・図表レンダリング検証ドキュメント](architecture_diagrams.md)
- 標準相対リンク（未存在ファイル・寛容処理確認）: [未作成の検証ルール仕様](concepts/uncreated-validation-rule.md)
- Wiki リンク（ターゲットのみ）: [[architecture_diagrams]] を参照
- Wiki リンク（エイリアス指定）: 詳細は [[validation-rules|OKF 検証ルール定義]] および [[knowledge-bundle-layout|バンドル構成規約]] を確認すること
- コード内リテラル（変換対象外であることの確認）: インラインコードの `[[do-not-convert]]` はそのまま維持される

```markdown
<!-- コードブロック内の Wiki リンクもそのまま保持されること -->
See [[raw-wikilink-inside-code-block|raw label]] for details.
```

## 3. OKF ナレッジ変換フロー

```mermaid
flowchart LR
    B["OKF Knowledge Bundle\n(index.md / concepts/*.md)"] --> P["Forgiving Consumer\n(Front Matter 抽出)"]
    P --> W["Wikiリンク正規化\n([[target|label]])"]
    W --> M["OKF メタ情報ボックス生成\n(type / tags / generated / sources)"]
    M --> PDF["配布用 PDF 出力\n(表紙 + 目次 + 本文)"]
```

```plantuml
@startuml
class KnowledgeBundle {
  +index: index.md
  +log: log.md
}
class ConceptDocument {
  +type: String
  +title: String
  +description: String
  +tags: List<String>
  +generated: GeneratedSignal
  +sources: List<String>
}
KnowledgeBundle "1" *-- "1..*" ConceptDocument : contains
@enduml
```
