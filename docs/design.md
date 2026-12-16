# 全体設計書 (System Design)

本ドキュメントは、[要求仕様書](./requirements.md) に基づき、Markdown → PDF 変換ツールの共通設計および 3 つの実装バリエーション（**案 B → 案 C → 案 A**）の設計・実測比較結果をまとめる。

---

## 1. ディレクトリ構成と共通インターフェース

全 3 案を同一条件で実装・比較できるよう、`variants/` 配下に各案を独立配置し、入力サンプル（`sample/`）および `compose.yml` ベースの実行インターフェースを統一する。

```text
markdown_convert/
├── docs/
│   ├── requirements.md            # 要求仕様書
│   └── design.md                  # 本設計書（比較結果を含む）
├── sample/                        # 全案共通の検証用 Markdown 群
│   ├── additional_notes.md
│   ├── architecture_diagrams.md   # Mermaid 9図 / PlantUML 9図の網羅・複雑 UML サンプル
│   ├── issues.md
│   ├── okf_knowledge_sample.md    # OKF (Open Knowledge Format) 準拠サンプル
│   └── summary.md
├── variants/
│   ├── b-mkdocs-kroki/            # 案 B: Material for MkDocs + Kroki（実装済）
│   ├── c-single-container/        # 案 C: 単一 Dockerfile 完結構成（実装済）
│   └── a-python-kroki/            # 案 A: 軽量 Python (WeasyPrint) + Kroki（次フェーズ）
├── convert.ps1                    # 既存 HTML 版（オフライン PowerShell）
└── convert_oss.ps1                # 既存 HTML 版（CDN/OSS PowerShell）
```

### 1.1 全案共通の入出力・動作仕様

| 項目                           | 仕様                                                                                                                                                                                                                                                     |
| :----------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **実行定義**                   | マルチコンテナ・単一コンテナを問わず `compose.yml` を配置し、`docker compose run --rm converter` で実行する。                                                                                                                                            |
| **出力単位（初期デフォルト）** | `CONVERT_MODE=per-file`：入力ディレクトリ内の各 `.md` ファイルごとに `<stem>.pdf` を出力する。                                                                                                                                                           |
| **結合拡張性**                 | `CONVERT_MODE=merge`（または `--mode merge`）：複数 `.md` を 1 つの PDF（`combined.pdf` 等）へ結合出力できる構造を最初から備える。                                                                                                                       |
| **メタデータ・OKF 対応**       | YAML Front Matter（標準および **OKF: Open Knowledge Format** の `type`, `description`, `tags`, `generated`, `sources`, `status` 等）を寛容（Forgiving Consumer）に解析し、表紙・メタ情報ボックスへ反映。`[[wiki-link]]` や未解決リンクも安全に処理する。 |
| **余白・コンテンツ領域**       | A4 縦で上下 `12mm`・左右 `10mm` の狭余白とし、ヘッダー・フッターをコンパクトに抑えて本文・図表の描画領域（約 `190mm x 273mm`）を広く確保する。                                                                                                           |
| **ファイル権限（NFR-06）**     | `compose.yml` の `user: "${HOST_UID:-1000}:${HOST_GID:-1000}"` により、生成 PDF をホストユーザー所有で出力する。                                                                                                                                         |
| **オフライン完結性**           | イメージ構築完了後は外部 CDN・外部フォント・外部図表 API へ通信せず完結する。                                                                                                                                                                            |

---

## 2. 案 B: Material for MkDocs + Kroki（実装済）

### 2.1 コンポーネント構成

```mermaid
flowchart LR
    IN["ホスト入力ボリューム (../../sample -> /input:ro)"] --> CONV["converter コンテナ (Python 3.14 + mkdocs-material + mkdocs-to-pdf + mkdocs-kroki-plugin + M PLUS)"]
    CONV -- "HTTP POST /plantuml/svg, /mermaid/svg" --> KROKI["kroki コンテナ (yuzutech/kroki)"]
    KROKI -- "HTTP :8002" --> MERMAID["mermaid コンテナ (yuzutech/kroki-mermaid)"]
    CONV --> OUT["ホスト出力ボリューム (./output -> /output)"]
```

### 2.2 処理シーケンス（ファイル単位変換モード）

```mermaid
sequenceDiagram
    participant User as 利用者
    participant Script as convert.py
    participant MkDocs as MkDocs + Plugins
    participant Kroki as Kroki + Mermaid

    User->>Script: docker compose run --rm converter
    Script->>Kroki: GET /health (起動待機)
    Kroki-->>Script: 200 OK
    loop 各 Markdown ファイル (.md)
        Script->>Script: Front Matter 抽出 / puml フェンス正規化 / 一時 mkdocs.yml 生成
        Script->>MkDocs: mkdocs build (ENABLE_PDF_EXPORT=1)
        MkDocs->>Kroki: POST /mermaid/svg, POST /plantuml/svg
        Kroki-->>MkDocs: 画像データ返却（ローカル埋め込み）
        MkDocs->>MkDocs: WeasyPrint で表紙 + 目次 + 本文 + しおり PDF 生成
        Script->>Script: /output/<stem>.pdf へコピー
    end
    Script-->>User: 完了ログ + 終了コード 0
```

### 2.3 主要な設計判断と工夫
- **全図表（Mermaid + PlantUML）の 100% ベクター SVG 埋め込み（`KROKI_FORMAT=svg`）**:
  - Mermaid の既定設定では SVG 内に HTML `<foreignObject>` を出力するため、WeasyPrint で直接描画するとラベルが欠落する問題がある。
  - `convert.py` が Mermaid コードブロックへ `%%{init: {"htmlLabels": false, ...}}%%` を自動注入して `<foreignObject>` のない純粋 SVG `<text>` へ切り替えることで、**PlantUML・Mermaid ともにラスター画像（`/Subtype /Image`）ゼロの 100% ベクター SVG 埋め込み**を実現した（図内テキストの検索・コピーにも対応）。
  - フォールバックとして `--kroki-format png`（または `KROKI_FORMAT=png`）も引き続き利用可能。
- **完全オフライン設定**:
  - `theme.font: false` を指定して Material テーマによる Google Fonts 外部取得を無効化。
  - コンテナ内に `fonts-mplus`（`M PLUS 1` / `M PLUS 1 Code`）・`fonts-vlgothic`（全角記号・補助漢字フォールバック）・`fonts-liberation`（Arial 同一メトリクス）・`fonts-dejavu-core` を同梱し、公式 `yuzutech/kroki` / `yuzutech/kroki-mermaid` と合わせて日本語完全対応を実現。
  - MkDocs フック（[hooks.py](../variants/b-mkdocs-kroki/hooks.py)）により Kroki 生成 SVG のフォント整合・Pie チャート余白・GitGraph ラベル幅・StateDiagram 中央揃えを自動補正。
- **最小・最新パッケージ構成**:
  - `requirements.txt` は `mkdocs-material` / `mkdocs-to-pdf` / `mkdocs-kroki-plugin` の **3 パッケージのみ（バージョン指定なし・最新版取得）** とし、推移依存の `PyYAML` 等は明示記載しない。
- **OKF（Open Knowledge Format）対応**:
  - `type`, `description`, `tags`, `generated.at/by`, `sources`, `status`, `lifecycle` および任意の未知フィールドを寛容に処理し、表紙サブタイトル・著者・日付および本文冒頭のコンパクトな OKF メタ情報ボックスへ自動反映。
  - コードブロック外の `[[target]]` / `[[target|label]]` を可読な参照表現へ変換し、未解決相対リンクがあってもビルド中断しない。
- **狭余白・WeasyPrint 70 オーバーフロー対策**:
  - `mkdocs-to-pdf` の既定 `@page` 上下余白（`25mm`）を [styles.scss](../variants/b-mkdocs-kroki/styles/styles.scss) で **`12mm 10mm 12mm 10mm`** へ縮小し、コンテンツ領域を大幅に拡大。
  - WeasyPrint 70 では印刷領域を超える高さの非分割画像や改ページ連鎖があると以降のページが打ち切られる特性があるため、図表の `max-height` を `215mm` に制限し、16 図すべて（15 ページ）が欠落なく出力されることを確認。

### 2.4 実行方法（案 B）

```bash
cd variants/b-mkdocs-kroki

# ビルド
docker compose build

# デフォルト実行（md 毎に PDF 出力）
docker compose run --rm converter
docker compose down

# 結合モード（拡張機能）で実行する場合
docker compose run --rm -e CONVERT_MODE=merge -e MERGED_NAME=all_docs.pdf converter
docker compose down
```

### 2.5 図表フォーマットの運用選択（全 SVG vs PlantUML=SVG / Mermaid=PNG）

案 B（WeasyPrint ベース）では、現状 **全図表 SVG 埋め込み** をデフォルトとしているが、Mermaid の `<foreignObject>` 非対応に伴う制約（`htmlLabels: false` 注入・[hooks.py](../variants/b-mkdocs-kroki/hooks.py) による SVG 後処理、`stateDiagram-v2` の左寄せ等）が存在する。運用要件に応じて **「PlantUML = SVG / Mermaid = PNG」** へ切り替える選択肢を以下に整理する。

#### 方式比較

| 観点                             | 現状: 全図表 SVG (`KROKI_FORMAT=svg`)                                                   | 代替: PlantUML=SVG / Mermaid=PNG                                                   |
| :------------------------------- | :-------------------------------------------------------------------------------------- | :--------------------------------------------------------------------------------- |
| **Mermaid のレイアウト忠実度**   | △ `htmlLabels: false` 起因の微差あり（例: `stateDiagram-v2` ブロック内の左寄せ）        | ◎ **Kroki 内 Chromium が本家そのままに描画**（中央揃え・枠幅・改行すべて完全一致） |
| **コードの単純さ・保守性**       | △ `inject_mermaid_svg_init()` と [hooks.py](../variants/b-mkdocs-kroki/hooks.py) が必要 | ◎ **`hooks.py` も `init` 注入も不要**になり、図種追加時の SVG 補正メンテが不要     |
| **PDF ファイルサイズ**           | ◎ 軽量（`architecture_diagrams.pdf`: **843.3 KB**）                                     | ○ やや増加（`architecture_diagrams.pdf`: 約 1.56 MB）                              |
| **図内テキスト検索・拡大鮮明さ** | ◎ PlantUML / Mermaid ともベクター検索可                                                 | ○ PlantUML はベクター検索可、Mermaid は高解像度 PNG（拡大時わずかにジャギー）      |

#### 「PlantUML = SVG / Mermaid = PNG」へ切り替える方法

1. **ビルド不要の即時テスト（一時的に全図表 PNG で回避したい場合）**:
   ```bash
   cd variants/b-mkdocs-kroki
   docker compose run --rm -e KROKI_FORMAT=png converter
   ```
2. **恒久的に「PlantUML = SVG / Mermaid = PNG」のシンプル構成へ戻す場合**:
   - [convert.py](../variants/b-mkdocs-kroki/convert.py) の `build_mkdocs_config()` 内 `kroki_cfg` を以下に変更する：
     ```python
     kroki_cfg["file_types"] = ["svg"]
     kroki_cfg["file_type_overrides"] = {"mermaid": "png"}
     ```
   - [convert.py](../variants/b-mkdocs-kroki/convert.py) の `inject_mermaid_svg_init()` 呼び出し（`svg_mermaid` 引数）と `"hooks": ["hooks.py"]` を削除し、[hooks.py](../variants/b-mkdocs-kroki/hooks.py) および [Dockerfile](../variants/b-mkdocs-kroki/Dockerfile) の `COPY hooks.py` 行を削除する。
   - 再ビルド（`docker compose build`）すれば、`hooks.py` なしで Mermaid 崩れゼロの構成へ即時移行できる。

---

## 3. 案 C: 単一コンテナ完結構成（実装済）

### 3.1 コンポーネント構成

```mermaid
flowchart LR
    IN["ホスト入力ボリューム (../../sample -> /input:ro)"] --> CONV["単一 converter コンテナ (Python 3.12 + markdown-it-py + Pygments + WeasyPrint + mmdc/Chromium + plantuml/JRE + Graphviz + M PLUS / VL Gothic)"]
    CONV --> OUT["ホスト出力ボリューム (./output -> /output)"]
```

### 3.2 主要な設計判断と工夫
- **1 コンテナ完結（Kroki サーバー不要）**:
  - `yuzutech/kroki` / `kroki-mermaid` を起動せず、単一コンテナ内に `plantuml`（JRE + Graphviz）と `@mermaid-js/mermaid-cli`（システム `chromium` を流用し二重ダウンロードを回避）を同梱。
- **図表フォーマット**:
  - **PlantUML**: `plantuml -tsvg -pipe -charset UTF-8` により **100% ベクター SVG** 出力。
  - **Mermaid**: `mmdc -s 2 -b white` による高解像度 PNG をデフォルトとし、`hooks.py` や `htmlLabels: false` ハックなしで `stateDiagram-v2` 中央揃え・GitGraph 枠フィット・Pie タイトル表示を実現（`MERMAID_FORMAT=svg` への切替も可）。
- **最小 Python 依存構成**:
  - [requirements.txt](../variants/c-single-container/requirements.txt) は `markdown-it-py` / `mdit-py-plugins` / `Pygments` / `PyYAML` / `weasyprint` の 5 パッケージのみ（バージョン指定なし最新版）。
- **自作 HTML/CSS Paged Media**:
  - [pdf.css](../variants/c-single-container/styles/pdf.css) により A4 狭余白（`12mm 10mm`）、表紙（`@page :first`）、目次自動ページ番号（`target-counter`）、PDF しおり（`bookmark-level`）、OKF メタボックス・Wiki リンクを完全制御。

### 3.3 実行方法（案 C）

```bash
cd variants/c-single-container
mkdir -p output

# ビルド
docker compose build

# デフォルト実行（md 毎に PDF 出力）
docker compose run --rm converter

# 結合モード（拡張機能）で実行する場合
docker compose run --rm -e CONVERT_MODE=merge -e MERGED_NAME=all_docs.pdf converter
```

---

## 4. 案 A（実装予定）

- **案 A（`variants/a-python-kroki/`）**: Python + WeasyPrint による最小自作 HTML/CSS パイプライン + Kroki 構成（案 C の HTML/CSS パイプラインをベースに、重い JRE/Node/Chromium を Kroki へ分離して極限まで軽量化する構成・次フェーズ実装予定）。

---

## 5. 実装比較マトリクス（順次更新）

| 比較項目                              | 案 B: Material for MkDocs + Kroki                                                                                                                                                                                                                                                    | 案 C: 単一コンテナ完結                                                                                                                                                                                                         | 案 A: 軽量 Python + Kroki |
| :------------------------------------ | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------------------ |
| **ステータス**                        | 実装・検証完了                                                                                                                                                                                                                                                                       | **実装・検証完了**                                                                                                                                                                                                             | 未実装（次）              |
| **コンテナ数**                        | 3（`converter`, `kroki`, `mermaid`）                                                                                                                                                                                                                                                 | **1（`converter` のみ）**                                                                                                                                                                                                      | 3（予定）                 |
| **依存パッケージ指定**                | `requirements.txt` 3 行（バージョン指定なし最新版）                                                                                                                                                                                                                                  | `requirements.txt` 5 行（バージョン指定なし最新版）＋ `mermaid-cli`                                                                                                                                                            | 計測予定                  |
| **イメージ合計サイズ（実測）**        | 約 6.34 GB（`converter` 685 MB + `kroki` 3.94 GB + `kroki-mermaid` 1.71 GB）                                                                                                                                                                                                         | **2.86 GB**（単一イメージのみ）                                                                                                                                                                                                | 計測予定                  |
| **初回ビルド時間（converter）**       | 約 40〜44 秒（キャッシュ時 約 1〜4 秒）                                                                                                                                                                                                                                              | **約 131 秒**（約 2 分 12 秒）                                                                                                                                                                                                 | 計測予定                  |
| **変換速度（5 ファイル `per-file`）** | **10.40 秒**（18 図入り 16 頁 `architecture_diagrams.md`: 4.25 秒 / **843.3 KB**、OKF サンプル: 1.79 秒）                                                                                                                                                                            | **14.90 秒**（図表なし文書: **0.17〜0.30 秒**、18 図入り `architecture_diagrams.md`: 12.55 秒 / **2014.1 KB**、OKF サンプル: 1.70 秒）                                                                                         | 計測予定                  |
| **変換速度（結合 `merge`）**          | **2.41 秒**（4 ファイル検証時）                                                                                                                                                                                                                                                      | **14.46 秒**（5 ファイル全結合 / 2778.4 KB）                                                                                                                                                                                   | 計測予定                  |
| **表紙・目次・ページ番号・しおり**    | ◎ `mkdocs-to-pdf` 標準で高精度生成（`/Outlines`, `/Annots` 確認済）                                                                                                                                                                                                                  | ◎ 自作 CSS Paged Media で高精度生成（`/Outlines`, `/Annots`, `/Link` 確認済）                                                                                                                                                  | 検証予定                  |
| **Mermaid / PlantUML 日本語**         | ◎ 全 18 図種すべて **100% ベクター SVG**（ただし `hooks.py` 補正要、`stateDiagram-v2` 左寄せ残存）                                                                                                                                                                                   | ◎ PlantUML: **ベクター SVG**、Mermaid: **2x 高解像度 PNG**（`hooks.py` なしでレイアウト崩れゼロ）                                                                                                                              | 検証予定                  |
| **OKF フォーマット対応**              | ◎ Front Matter・未知フィールド寛容・Wiki リンク・未解決リンクすべて正常処理                                                                                                                                                                                                          | ◎ 同左（すべて正常処理）                                                                                                                                                                                                       | 検証予定                  |
| **強み**                              | Material の洗練された UI・`mkdocs-to-pdf` による省コードな表紙/目次生成・3 パッケージのみの簡潔な `requirements.txt`。                                                                                                                                                               | **1 コンテナ完結で運用・CI 導入が最も簡単**、合計ディスク占有も案 B の半分以下（2.86 GB）、図表なし文書の変換が爆速（0.2 秒前後）、Mermaid 描画が本家準拠で崩れなし。                                                          | 検証予定                  |
| **弱み・注意点**                      | (1) Kroki 含めイメージ合計が大きい（6 GB 超）。(2) Material for MkDocs が **2027-05-05 EOL 予告**。(3) WeasyPrint 70 の SVG 制約により `hooks.py` 補正が必要。(4) 大きい図表直前の見出し孤立が起きやすい。                                                                           | (1) 単一 `Dockerfile` 内に JRE + Node + Chromium を含むため**ビルド時間が長い（約 2 分 12 秒）**。(2) 図表 1 点ごとに `mmdc` / `plantuml` プロセスを起動するため、図表が多い文書は常駐 Kroki より遅い（12.55 秒 vs 4.25 秒）。 | 検証予定                  |
