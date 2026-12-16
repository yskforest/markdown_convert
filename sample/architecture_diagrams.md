---
title: 総合 UML・図表レンダリング検証ドキュメント
subtitle: Mermaid / PlantUML 網羅テスト（複雑図・日本語ラベル・高密度レイアウト）
author: アーキテクチャ検証チーム
date: 2026-12-16
version: 2.0.0
---

# 総合 UML・図表レンダリング検証ドキュメント

本ドキュメントは、Mermaid および PlantUML の主要図種（複雑なネスト構造・スイムレーン・並行状態・多対多 ER・配置図等を含む）と日本語組版・余白・改ページ制御を網羅的に検証するためのサンプルである。

## 1. 検証対象一覧

| エンジン | 検証する図種 | 主な検証観点 |
| :--- | :--- | :--- |
| **Mermaid** | Flowchart / Sequence / Class / State / ER / Gantt / GitGraph / Pie | 複合サブグラフ・並行処理・日本語折り返し・横長図のスケーリング |
| **PlantUML** | UseCase / Class / Sequence / Activity / State / Component / Deployment / MindMap / WBS | パッケージネスト・スイムレーン・並行状態領域・ベクター SVG 日本語描画 |

---

## 2. Mermaid 図表（網羅・複雑構成）

### 2.1 複合フローチャート（マイクロサービス・エラー処理込み）

```mermaid
flowchart TB
    subgraph ClientLayer["クライアント / CI 層"]
        U["利用者 CLI / GitHub Actions"]
        W["Watcher / 定期バッチ"]
    end

    subgraph PreProcess["前処理・解析パイプライン"]
        L["Markdown ローダー (UTF-8 / OKF)"]
        FM["Front Matter 解析 (Forgiving Consumer)"]
        WL["Wikiリンク / 相対パス解決"]
        SPLIT{"コードブロック種別判定"}
    end

    subgraph DiagramEngine["図表レンダリング層 (ローカル完結)"]
        direction LR
        KR["Kroki ゲートウェイ (:8000)"]
        MM["Mermaid ワーカー (:8002 / Chromium)"]
        PU["PlantUML エンジン (JVM + Graphviz)"]
        KR --> MM
        KR --> PU
    end

    subgraph PdfPipeline["PDF 組版・出力層"]
        HTML["HTML 統合 (表紙 + 目次 + 本文)"]
        CSS["CSS Paged Media 適用 (A4 / 狭余白)"]
        WP["WeasyPrint レンダリング"]
        OUT[("出力 PDF (/output/*.pdf)")]
        ERR["エラーログ出力 (終了コード != 0)"]
    end

    U --> L
    W --> L
    L --> FM --> WL --> SPLIT
    SPLIT -- "mermaid" --> KR
    SPLIT -- "plantuml / puml" --> KR
    SPLIT -- "通常 Markdown" --> HTML
    MM -- "PNG 返却" --> HTML
    PU -- "SVG 返却" --> HTML
    KR -. "構文エラー / タイムアウト" .-> ERR
    HTML --> CSS --> WP
    WP -- "成功" --> OUT
    WP -. "描画例外" .-> ERR
```

### 2.2 複雑シーケンス図（認証・キャッシュ・並列描画・フォールバック）

```mermaid
sequenceDiagram
    autonumber
    actor Dev as 開発者
    participant CLI as 変換ワーカー
    participant Cache as 図表キャッシュ
    participant Kroki as Kroki サーバー
    participant Mermaid as Mermaid コンパニオン
    participant PDF as PDF エンジン

    Dev->>+CLI: docker compose run --rm converter
    CLI->>Kroki: GET /health
    Kroki-->>CLI: 200 OK (稼働確認)

    loop 対象 Markdown ファイルごと
        CLI->>CLI: OKF Front Matter 抽出 & Wikiリンク変換
        par 図表ブロックの並列変換
            CLI->>Cache: Mermaid ハッシュ照会
            alt キャッシュヒット
                Cache-->>CLI: 既存 PNG 返却
            else キャッシュミス
                CLI->>+Kroki: POST /mermaid/png
                Kroki->>+Mermaid: 描画委譲 (Headless Chromium)
                Mermaid-->>-Kroki: PNG バイナリ
                Kroki-->>-CLI: 200 OK (PNG)
                CLI->>Cache: キャッシュ保存
            end
        and PlantUML ブロック処理
            CLI->>+Kroki: POST /plantuml/svg
            Kroki-->>-CLI: 200 OK (ベクター SVG)
        end

        opt 表紙・目次オプション有効時
            CLI->>CLI: 表紙データ・目次アンカー構築
        end

        CLI->>+PDF: HTML + 印刷 CSS レンダリング要求
        Note over PDF: A4 縦 / 12mm 余白 / しおり生成
        PDF-->>-CLI: 完成 PDF 書き込み完了
    end
    CLI-->>-Dev: 全件変換完了 (Exit Code 0)
```

### 2.3 クラス図（継承・コンポジション・インターフェース・ジェネリクス）

```mermaid
classDiagram
    class DocumentPipeline {
        -Path inputDir
        -Path outputDir
        -ConvertMode mode
        -DiagramRenderer renderer
        +execute() List~ConversionResult~
        -discoverFiles() List~Path~
    }

    class DiagramRenderer {
        <<interface>>
        +render(source: str, kind: DiagramKind) bytes
        +healthCheck() bool
    }

    class KrokiRenderer {
        -str baseUrl
        -int timeoutSec
        +render(source: str, kind: DiagramKind) bytes
        +healthCheck() bool
    }

    class LocalCliRenderer {
        -str mmdcPath
        -str plantumlJar
        +render(source: str, kind: DiagramKind) bytes
        +healthCheck() bool
    }

    class OkfDocument {
        +str type
        +str title
        +str description
        +List~str~ tags
        +Dict~str, Any~ extraFields
        +toCoverMeta() CoverMetadata
    }

    class CoverMetadata {
        +str title
        +str subtitle
        +str author
        +str date
        +str version
    }

    class ConvertMode {
        <<enumeration>>
        PER_FILE
        MERGE
    }

    DiagramRenderer <|.. KrokiRenderer : implements
    DiagramRenderer <|.. LocalCliRenderer : implements
    DocumentPipeline o-- DiagramRenderer : uses
    DocumentPipeline *-- ConvertMode
    DocumentPipeline ..> OkfDocument : parses
    OkfDocument --> CoverMetadata : maps to
```

### 2.4 状態遷移図（複合状態・分岐・フォーク／ジョイン）

```mermaid
stateDiagram-v2
    [*] --> 初期化
    初期化 --> ヘルスチェック : 起動完了
    ヘルスチェック --> 待機中 : サービス正常
    ヘルスチェック --> 異常終了 : タイムアウト

    state 変換ジョブ実行 {
        [*] --> ファイル解析
        state 解析分岐 <<choice>>
        ファイル解析 --> 解析分岐 : パース完了
        解析分岐 --> 図表変換並列 : 図表あり
        解析分岐 --> HTML生成 : 図表なし

        state 図表変換並列 {
            state fork_state <<fork>>
            state join_state <<join>>
            [*] --> fork_state
            fork_state --> Mermaid描画
            fork_state --> PlantUML描画
            Mermaid描画 --> join_state
            PlantUML描画 --> join_state
            join_state --> [*]
        }

        図表変換並列 --> HTML生成 : 全図表OK
        HTML生成 --> PDF組版 : CSS適用
        PDF組版 --> 出力検証 : 書込完了
        出力検証 --> [*]
    }

    待機中 --> 変換ジョブ実行 : 変換開始
    変換ジョブ実行 --> 正常終了 : 全ファイル完了
    変換ジョブ実行 --> 異常終了 : 構文/IOエラー
    正常終了 --> [*]
    異常終了 --> [*]
```

### 2.5 ER 図（複数テーブル・PK/FK/UK・カーディナリティ）

```mermaid
erDiagram
    KNOWLEDGE_BUNDLE ||--o{ DOCUMENT : "包含する"
    DOCUMENT ||--o{ DOCUMENT_TAG : "タグ付け"
    TAG ||--o{ DOCUMENT_TAG : "参照される"
    DOCUMENT ||--o{ DIAGRAM_BLOCK : "図表を持つ"
    DOCUMENT ||--o{ CONVERSION_JOB : "変換履歴"
    USER ||--o{ CONVERSION_JOB : "実行者"

    KNOWLEDGE_BUNDLE {
        uuid bundle_id PK
        string name UK
        string okf_version
        timestamp updated_at
    }
    DOCUMENT {
        uuid doc_id PK
        uuid bundle_id FK
        string rel_path UK
        string okf_type
        string title
        string status
        jsonb extra_frontmatter
    }
    TAG {
        int tag_id PK
        string name UK
    }
    DOCUMENT_TAG {
        uuid doc_id PK,FK
        int tag_id PK,FK
    }
    DIAGRAM_BLOCK {
        uuid block_id PK
        uuid doc_id FK
        string engine
        string content_hash
        string output_format
    }
    CONVERSION_JOB {
        uuid job_id PK
        uuid doc_id FK
        uuid user_id FK
        string variant
        int duration_ms
        string result_status
    }
    USER {
        uuid user_id PK
        string email UK
        string role
    }
```

### 2.6 ガントチャート（フェーズ・クリティカルパス・マイルストーン）

```mermaid
gantt
    title Markdown to PDF ツール開発・比較評価スケジュール
    dateFormat  YYYY-MM-DD
    axisFormat  %m/%d

    section 要件・設計
    要求仕様書作成           :done,    req, 2026-12-01, 2d
    OKF・UMLサンプル整備     :done,    smp, after req, 2d

    section 案B (MkDocs + Kroki)
    Dockerfile/Compose構築   :done,    b1, after smp, 2d
    PDF検証・余白最適化      :active,  b2, after b1, 2d

    section 案C (単一コンテナ)
    統合イメージ構築         :crit,    c1, after b2, 3d
    図表・組版品質検証       :         c2, after c1, 2d

    section 案A (軽量Python + Kroki)
    HTML/CSSパイプライン実装 :crit,    a1, after c2, 3d
    3案最終比較・選定完了    :milestone, m1, after a1, 0d
```

### 2.7 Git グラフ & 円グラフ

```mermaid
gitGraph
    commit id: "init: PowerShell HTML版"
    branch feat/requirements
    checkout feat/requirements
    commit id: "docs: 要求仕様書"
    checkout main
    merge feat/requirements tag: "v1.1"
    branch feat/option-b
    checkout feat/option-b
    commit id: "feat: MkDocs + Kroki"
    commit id: "feat: OKF & 狭余白対応"
    checkout main
    merge feat/option-b tag: "v2.0-b"
    branch feat/option-c
    checkout feat/option-c
    commit id: "wip: 単一コンテナ案"
```

```mermaid
pie showData
    title 案B 変換処理時間の内訳目安 (architecture_diagrams.md)
    "Kroki 図表レンダリング (Mermaid/PlantUML)" : 48
    "WeasyPrint PDF 組版・フォント埋込" : 34
    "MkDocs Markdown 解析・HTML生成" : 13
    "前処理 (OKF抽出・ファイルIO)" : 5
```

---

## 3. PlantUML 図表（網羅・複雑構成）

### 3.1 ユースケース図（複数アクター・include / extend）

```plantuml
@startuml
left to right direction
skinparam packageStyle rectangle

actor "開発者" as Dev
actor "技術ライター" as Writer
actor "CI/CD パイプライン" as CI
actor "管理者" as Admin

rectangle "Markdown to PDF 変換システム" {
  usecase "単一/複数MDをファイル毎PDF変換" as UC1
  usecase "複数MDを1つのPDFへ結合" as UC2
  usecase "OKF Front Matter を表紙・メタ表示" as UC3
  usecase "Mermaid / PlantUML を図表描画" as UC4
  usecase "目次・しおり・ページ番号を自動付与" as UC5
  usecase "カスタム印刷CSSを適用" as UC6
  usecase "オフライン閉域環境で実行" as UC7

  UC1 ..> UC3 : <<include>>
  UC1 ..> UC4 : <<include>>
  UC1 ..> UC5 : <<include>>
  UC2 ..> UC1 : <<extend>>
  UC6 ..> UC1 : <<extend>>
  UC7 ..> UC4 : <<include>>
}

Dev --> UC1
Dev --> UC2
Writer --> UC1
Writer --> UC6
CI --> UC1
CI --> UC7
Admin --> UC7
@enduml
```

### 3.2 複雑クラス図（DDD パッケージ構成・多重度・注釈）

```plantuml
@startuml
skinparam classAttributeIconSize 0

package "domain.document" {
  abstract class BaseDocument {
    #path: Path
    #rawContent: String
    +{abstract} parse(): ParsedDocument
  }

  class StandardMarkdownDocument {
    +extractH1Title(): String
  }

  class OkfKnowledgeDocument {
    +conceptType: String
    +tags: List<String>
    +sources: List<URI>
    +generatedMeta: Map<String, String>
    +resolveWikiLinks(): String
  }

  BaseDocument <|-- StandardMarkdownDocument
  BaseDocument <|-- OkfKnowledgeDocument
}

package "domain.rendering" {
  interface DiagramRenderer <<interface>> {
    +supports(kind: DiagramType): Boolean
    +render(source: String, format: OutputFormat): ByteArray
  }

  enum DiagramType {
    MERMAID
    PLANTUML
  }

  enum OutputFormat {
    SVG
    PNG
  }

  class KrokiHttpRenderer {
    -endpoint: URI
    -retryCount: Int
    +render(source: String, format: OutputFormat): ByteArray
  }

  DiagramRenderer <|.. KrokiHttpRenderer
  KrokiHttpRenderer ..> DiagramType
  KrokiHttpRenderer ..> OutputFormat
}

package "application.service" {
  class PdfConversionOrchestrator {
    -mode: ConvertMode
    -includeCover: Boolean
    -includeToc: Boolean
    +run(inputDir: Path, outputDir: Path): JobReport
  }

  PdfConversionOrchestrator "1" o-- "1..*" BaseDocument : 処理対象
  PdfConversionOrchestrator "1" --> "1" DiagramRenderer : 図表委譲
}

note right of OkfKnowledgeDocument
  OKF 寛容消費モデル準拠:
  未知フィールド・未解決リンクでも
  例外停止せず PDF 生成を継続する
end note
@enduml
```

### 3.3 複雑シーケンス図（box・alt・loop・group・activate）

```plantuml
@startuml
autonumber
actor "利用者" as User

box "Converter コンテナ" #EEF2FF
  participant "CLI / Entrypoint" as CLI
  participant "OKF パーサー" as Parser
  participant "PDF ビルダー\n(MkDocs / WeasyPrint)" as Builder
end box

box "ローカル図表ネットワーク" #F0FDF4
  participant "Kroki Gateway" as Kroki
  participant "Mermaid Service" as Mermaid
  database "PlantUML / Graphviz" as PUML
end box

User -> CLI : docker compose run --rm converter
activate CLI

CLI -> Kroki : GET /health
Kroki --> CLI : 200 OK

loop 入力ディレクトリ配下の全 *.md
  CLI -> Parser : ファイル読込 & メタデータ解析
  activate Parser
  Parser -> Parser : YAML Front Matter 抽出\n[[Wikiリンク]] 正規化
  Parser --> CLI : 正規化済み Markdown + CoverMeta
  deactivate Parser

  CLI -> Builder : PDF 生成ジョブ起動
  activate Builder

  group 図表ブロック一括変換
    alt Mermaid ブロック
      Builder -> Kroki : POST /mermaid/png
      activate Kroki
      Kroki -> Mermaid : 描画リクエスト
      activate Mermaid
      Mermaid --> Kroki : PNG イメージ
      deactivate Mermaid
      Kroki --> Builder : 200 OK (PNG)
      deactivate Kroki
    else PlantUML ブロック
      Builder -> Kroki : POST /plantuml/svg
      activate Kroki
      Kroki -> PUML : UML コンパイル
      PUML --> Kroki : ベクター SVG
      Kroki --> Builder : 200 OK (SVG)
      deactivate Kroki
    end
  end

  note right of Builder
    表紙(1頁) + 目次(2頁) + 本文(3頁〜)
    A4 狭余白 CSS + PDF しおり付与
  end note

  Builder --> CLI : /output/<stem>.pdf 保存完了
  deactivate Builder
end

CLI --> User : 全変換完了 (Exit 0)
deactivate CLI
@enduml
```

### 3.4 複雑アクティビティ図（3 スイムレーン・並列分岐・ループ）

```plantuml
@startuml
|利用者|
start
:Markdown ファイル群を配置\n(通常 MD / OKF バンドル);
:docker compose run --rm converter を実行;

|変換ワーカー (Converter)|
:入力ディレクトリを再帰走査 (*.md);
if (対象ファイルが存在するか?) then (いいえ)
  :エラーメッセージを出力;
  stop
else (はい)
endif

repeat
  :次の Markdown ファイルを読み込み;
  :YAML Front Matter (OKF含む) を抽出;
  :[[Wikiリンク]] / puml フェンスを正規化;

  fork
    :本文 Markdown を HTML へ変換;
  fork again
    |図表レンダラー (Kroki)|
    if (図表種別?) then (Mermaid)
      :Chromium で PNG レンダリング;
    elseif (PlantUML) then (PlantUML)
      :JVM + Graphviz で SVG レンダリング;
    else (なし)
      :スキップ;
    endif
  end fork

  |変換ワーカー (Converter)|
  :表紙・目次・本文・図表を統合;
  :CSS Paged Media で A4 PDF 生成;
  :/output/<相対パス>.pdf を出力;
repeat while (未処理のファイルが残っているか?) is (はい)
-> いいえ;

|利用者|
:生成された PDF を確認・配布;
stop
@enduml
```

### 3.5 複雑状態遷移図（複合状態・並行領域・履歴状態）

```plantuml
@startuml
[*] --> Idle : システム起動

state Idle {
  [*] --> WaitingForInput
  WaitingForInput --> ValidatingConfig : コマンド受信
}

Idle --> Processing : 設定検証OK
Idle --> Failed : 設定不正

state Processing {
  state "本文変換トラック" as TextTrack {
    [*] --> ParsingMarkdown
    ParsingMarkdown --> BuildingToc : 見出し抽出
    BuildingToc --> ReadyHtml : テンプレート適用
    ReadyHtml --> [*]
  }
  --
  state "図表変換トラック" as DiagramTrack {
    [*] --> DetectingBlocks
    state c <<choice>>
    DetectingBlocks --> c
    c --> RenderingMermaid : [mermaid]
    c --> RenderingPlantUML : [plantuml]
    c --> DiagramsReady : [図表なし]
    RenderingMermaid --> DiagramsReady
    RenderingPlantUML --> DiagramsReady
    DiagramsReady --> [*]
  }
}

Processing --> ComposingPdf : 両トラック完了
Processing --> Failed : レンダリング失敗

state ComposingPdf {
  [*] --> CoverPage : 表紙生成
  CoverPage --> TocPage : 目次・ページ番号計算
  TocPage --> BodyPages : 本文レイアウト・しおり付与
  BodyPages --> [*]
}

ComposingPdf --> Completed : 書込成功
Completed --> [*]
Failed --> [*]
@enduml
```

### 3.6 配置図・コンポーネント図（Docker ネットワーク・ボリューム構成）

```plantuml
@startuml
title 実行環境・配置構成図 (Docker Compose 閉域ネットワーク)

node "ホストマシン (Linux / WSL2 / macOS)" as Host {
  folder "入力ディレクトリ\n(./sample)" as HostIn
  folder "出力ディレクトリ\n(./output)" as HostOut

  frame "Docker Compose 内部ブリッジネットワーク (外部遮断可)" as Net {
    node "converter コンテナ\n(python:3.12-slim)" as ConvNode {
      artifact "convert.py" as Script
      component "MkDocs Material\n+ mkdocs-to-pdf" as MkDocs
      component "WeasyPrint\n(Cairo / Pango)" as Weasy
      database "Noto CJK JP\nフォント群" as Fonts
      Script --> MkDocs
      MkDocs --> Weasy
      Weasy ..> Fonts : フォント参照
    }

    node "kroki コンテナ\n(yuzutech/kroki)" as KrokiNode {
      component "Kroki HTTP API (:8000)" as KrokiAPI
      component "PlantUML / Graphviz" as PlantEngine
      KrokiAPI --> PlantEngine
    }

    node "mermaid コンテナ\n(yuzutech/kroki-mermaid)" as MermaidNode {
      component "Mermaid HTTP (:8002)\nHeadless Chromium" as MermaidEngine
    }
  }
}

HostIn -down-> Script : Bind Mount (:ro)
Script -up-> HostOut : Bind Mount (UID:1000)
MkDocs -right-> KrokiAPI : HTTP POST (SVG/PNG)
KrokiAPI -right-> MermaidEngine : HTTP POST (:8002)
@enduml
```

### 3.7 マインドマップ & WBS（PlantUML 非 UML 拡張図）

```plantuml
@startmindmap
* Markdown to PDF 変換ツール
** 入力仕様
*** 標準 Markdown / GFM
*** OKF (Open Knowledge Format)
**** YAML Front Matter
**** Forgiving Consumer
**** Wikiリンク ([[target]])
*** ファイル毎変換 (per-file)
*** 結合拡張 (merge)
** 図表レンダリング
*** Mermaid
**** Flowchart / Sequence / Class
**** State / ER / Gantt / Git / Pie
*** PlantUML
**** UseCase / Class / Sequence
**** Activity / State / Deployment
**** MindMap / WBS
** PDF 組版品質
*** 表紙自動挿入
*** 目次 + ページ番号 + しおり
*** 狭余白・広コンテンツ領域
*** 日本語フォント完全同梱
@endmindmap
```

```plantuml
@startwbs
* PDF変換ツール 3案比較プロジェクト
** 1. 要求仕様・共通設計
*** 1.1 要求仕様書 (requirements.md)
*** 1.2 網羅UML & OKFサンプル整備
*** 1.3 共通 compose.yml 仕様定義
** 2. 実装フェーズ (B -> C -> A)
*** 2.1 案B: Material for MkDocs + Kroki
*** 2.2 案C: 単一コンテナ完結構成
*** 2.3 案A: 軽量 Python + Kroki
** 3. 比較評価・選定
*** 3.1 イメージサイズ・ビルド時間比較
*** 3.2 変換速度・組版品質比較
*** 3.3 保守性・長期運用性評価
@endwbs
```
