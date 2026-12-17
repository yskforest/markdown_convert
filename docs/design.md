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
│   └── a-python-kroki/            # 案 A: 軽量 Python (WeasyPrint) + Kroki（実装済）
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
  - `yuzutech/kroki` / `kroki-mermaid` を起動せず、単一コンテナ内に最新版の `plantuml.jar`（`1.2026.10` + `default-jre-headless` + `graphviz`）と `@mermaid-js/mermaid-cli`（システム `chromium` を流用し二重ダウンロードを回避）を同梱（Debian 標準 `plantuml` パッケージは `1.2020.02` と古く日本語幅計算が崩れるため最新版を採用）。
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

## 4. 案 A: 軽量 Python (WeasyPrint) + Kroki 構成（実装済）

### 4.1 コンポーネント構成

```mermaid
flowchart LR
    IN["ホスト入力ボリューム (../../sample -> /input:ro)"] --> CONV["軽量 converter コンテナ (Python 3.12 + markdown-it-py + Pygments + WeasyPrint + M PLUS / VL Gothic)"]
    CONV -- "HTTP POST /plantuml/svg, /mermaid/png" --> KROKI["kroki コンテナ (yuzutech/kroki)"]
    KROKI -- "HTTP :8002" --> MERMAID["mermaid コンテナ (yuzutech/kroki-mermaid)"]
    CONV --> OUT["ホスト出力ボリューム (./output -> /output)"]
```

### 4.2 主要な設計判断と工夫
- **役割分離による極小 `converter` イメージ（433 MB / ビルド 13.2 秒）**:
  - 案 C と同じ HTML/CSS パイプライン（`markdown-it-py` + `Pygments` + `WeasyPrint` + [requirements.txt](../variants/a-python-kroki/requirements.txt) の最小 5 パッケージ）を保ちつつ、重い JRE/Graphviz/Node.js/Chromium を Kroki コンテナ群へ完全分離。
- **図表ハイブリッド戦略（`KROKI_FORMAT=auto`）**:
  - **PlantUML**: `POST /plantuml/svg` により **100% ベクター SVG** を取得。
  - **Mermaid**: `POST /mermaid/png` により Kroki 内 Chromium 描画のそのままの PNG を取得するため、案 B のような [hooks.py](../variants/b-mkdocs-kroki/hooks.py) や `htmlLabels: false` ハックが一切不要でレイアウト崩れが起きない。
  - 必要に応じ `--kroki-format svg` / `png` での統一出力も可能。
- **常駐 Kroki による高速変換**:
  - 図表ごとにプロセスを起動する案 C と異なり、常駐 Kroki へ HTTP POST するだけなので、18 図入りドキュメントも **6.42 秒**（全 5 ファイル **7.82 秒**）と 3 案中最速を達成。

### 4.3 実行方法（案 A）

```bash
cd variants/a-python-kroki
mkdir -p output

# ビルド
docker compose build

# デフォルト実行（md 毎に PDF 出力）
docker compose run --rm converter
docker compose down

# 結合モード（拡張機能）で実行する場合
docker compose run --rm -e CONVERT_MODE=merge -e MERGED_NAME=all_docs.pdf converter
docker compose down
```

---

## 5. Zensical 移行前提の拡張案（案 D・案 E：設計提案）

Material for MkDocs（2027-05-05 EOL 予告）から後継の **Zensical**（Rust コア + Python、検証イメージ実測 `0.1.2`）へ移行する場合、**従来の MkDocs Python プラグイン（`mkdocs-to-pdf`, `mkdocs-kroki-plugin` 等）は実行されず無視される**ため、案 B をそのまま移行することはできない。Zensical 前提での現実的な 2 案を以下に整理する。

### 5.1 案 D: 前処理 (OKF + Kroki) → `zensical build` → `mkdocs-exporter`（Playwright）構成

```mermaid
flowchart LR
    MD["Markdown (.md / OKF)"] --> PRE["Python 前処理 (OKF抽出 + Kroki 図表展開)"]
    PRE -- "POST /plantuml/svg, /mermaid/svg" --> KROKI["kroki コンテナ群"]
    PRE --> ZEN["zensical build (HTML サイト生成)"]
    ZEN --> EXP["mkdocs-exporter build (Playwright/Chromium で表紙・目次・PDF 化)"]
```

- **特徴**:
  - Zensical はレガシー MkDocs プラグインを実行できない一方、`mkdocs-exporter` は Zensical 向けの**実験的ポストビルドコマンド**（`zensical build` 後に `mkdocs-exporter build` を実行）を提供している。
  - Playwright（Headless Chromium）で印刷レンダリングを行うため、WeasyPrint で課題となった Mermaid `<foreignObject>` 付き SVG もそのまま描画可能。
  - Web サイト公開用 HTML と PDF のデザイン・Zensical 拡張記法を統一しやすい。
- **注意点**:
  - `mkdocs-exporter` の Zensical 対応はまだ **experimental（実験的）** 段階であり、今後の Zensical 本体アップデートやネイティブモジュール実装に伴う追従が必要。
  - Playwright 用 Chromium を同梱するため `converter` イメージが大きくなる（2 GB 超見込み）。

### 5.2 案 E: 役割分離ハイブリッド（Web 配信は Zensical、PDF 生成は案 A を共用）

```mermaid
flowchart TB
    MD["共通 Markdown ソース (.md / OKF / Mermaid / PlantUML)"] --> ZEN["Web 公開用: zensical build (HTML サイト専用)"]
    MD --> OPTA["PDF 出力用: 案 A converter (WeasyPrint 専用・433 MB)"]
    ZEN -. "PlantUML 等の事前展開" .-> KROKI["共有 Kroki コンテナ群"]
    OPTA -- "HTTP POST" --> KROKI
```

- **特徴**:
  - Zensical は得意領域である「超高速な静的 HTML サイト生成（ネイティブ Mermaid 対応）」に専念させ、PDF 変換は Zensical のプラグイン互換性に一切依存しない **案 A（`variants/a-python-kroki/`）** が担う。
  - 入力 Markdown 群（OKF Front Matter / Wiki リンク / `mermaid` / `plantuml`）と Kroki サーバーのみを共有するため、Zensical 移行過渡期でも PDF 出力が壊れず、`converter` も最小（433 MB）・最速（7.82 秒）を維持できる。
  - 将来 Zensical 本体に公式の PDF / Kroki モジュールが整った段階で、PDF 側を段階移行することも容易。
- **注意点**:
  - Web サイト（Zensical テーマ）と配布 PDF（自作 `pdf.css`）のテンプレートが別管理となる。

---

## 6. 実装・設計比較マトリクス（全 5 案比較）

> [!NOTE]
> **案 A・案 B・案 C** は `variants/` 配下に実装済みの**実測値**、**案 D・案 E** は Zensical（`0.1.2`）および `mkdocs-exporter` 仕様調査に基づく**設計上の見込み**である。

| 比較項目                 | 案 A: 軽量 Python + Kroki【実装済】                              | 案 B: Material for MkDocs + Kroki【実装済】                          | 案 C: 単一コンテナ完結【実装済】                                    | 案 D: Zensical + Kroki + mkdocs-exporter【設計案】                                 | 案 E: Zensical (Web) + 案 A (PDF) 役割分離【設計案】      |
| :----------------------- | :--------------------------------------------------------------- | :------------------------------------------------------------------- | :------------------------------------------------------------------ | :--------------------------------------------------------------------------------- | :-------------------------------------------------------- |
| **ステータス**           | **実装・検証完了**                                               | **実装・検証完了**                                                   | **実装・検証完了**                                                  | 未実装（設計提案）                                                                 | 未実装（設計提案：PDF 側は案 A で実装済）                 |
| **コンテナ数**           | 3（`converter`, `kroki`, `mermaid`）                             | 3（`converter`, `kroki`, `mermaid`）                                 | **1（`converter` のみ）**                                           | 3（`zensical+exporter`, `kroki`, `mermaid`）                                       | 3 + Web 用 1（Kroki 共有）                                |
| **依存パッケージ**       | Python 最小 5 行（版指定なし）                                   | MkDocs 系 3 行（版指定なし）                                         | Python 5 行 ＋ `mermaid-cli` ＋ `plantuml.jar`                      | `zensical`, `mkdocs-exporter`, Playwright, Python 前処理                           | Web: `zensical` / PDF: 案 A（Python 5 行）                |
| **イメージサイズ**       | `converter` **433 MB**（合計 約 6.08 GB）                        | `converter` 685 MB（合計 約 6.34 GB）                                | **2.83 GB**（単一イメージのみで最小合計）                           | `converter` 約 1.5〜2.5 GB 見込み（Chromium 含）                                   | PDF 側 **433 MB**（案 A と同一）                          |
| **初回ビルド時間**       | **約 13.2 秒（最速）**                                           | 約 40〜44 秒                                                         | 約 129 秒（約 2 分 9 秒）                                           | Playwright Chromium 導入により中〜長（見込み）                                     | PDF 側 **約 13.2 秒**（案 A と同一）                      |
| **5 ファイル変換速度**   | **7.82 秒（最速）**（18 図入り: 6.42 秒）                        | 10.40 秒（18 図入り: 4.25 秒）                                       | 13.89 秒（図表なし 0.17s / 18 図入り 11.68 秒）                     | Playwright 起動分やや増（`zensical build` 自体はミリ秒級）                         | PDF 側 **7.82 秒**（案 A と同一）                         |
| **表紙・目次・しおり**   | ◎ 自作 CSS Paged Media（`/Outlines`, `/Annots`, `/Link` 確認済） | ◎ `mkdocs-to-pdf` 標準（`/Outlines`, `/Annots` 確認済）              | ◎ 自作 CSS Paged Media（`/Outlines`, `/Annots`, `/Link` 確認済）    | ○ `mkdocs-exporter` のブック機能＋ Jinja テンプレートで生成                        | ◎ 案 A と同一（確認済）                                   |
| **Mermaid / PlantUML**   | ◎ PlantUML=SVG / Mermaid=PNG（`hooks.py` 不要・崩れゼロ）        | △ 全 SVG 時は `hooks.py` 要（`stateDiagram` 左寄せ残存、PNG 切替可） | ◎ PlantUML=SVG / Mermaid=2x PNG（`hooks.py` 不要・崩れゼロ）        | ◎ Chromium 描画のため `<foreignObject>` 含め標準 SVG 描画可（前処理で Kroki 展開） | ◎ PDF 側は案 A と同一（崩れゼロ）                         |
| **OKF フォーマット対応** | ◎ Front Matter 寛容・メタボックス・`[[wiki-link]]` 確認済        | ◎ 同左（確認済）                                                     | ◎ 同左（確認済）                                                    | ○ 前処理スクリプトで案 A/C と同等に実装可能                                        | ◎ PDF 側は案 A と同一（確認済）                           |
| **HTML サイト兼用**      | × PDF 専用（必要に応じ拡張可）                                   | ◎ HTML サイト兼用可（ただし 2027-05 EOL）                            | × PDF 専用                                                          | ◎ **Zensical の高速 HTML サイトと外観統一**                                        | ◎ **Zensical HTML + 安定 PDF の両立**                     |
| **Zensical 移行耐性**    | ○ Zensical 非依存で影響なし                                      | × 移行時にプラグイン廃止の影響を直接受ける                           | ○ Zensical 非依存で影響なし                                         | △ `mkdocs-exporter` の Zensical 対応（実験的）に依存                               | ◎ **最も堅牢**（Zensical 成熟まで PDF を保護）            |
| **強み**                 | 最軽量・ビルド最速・変換最速・CSS 完全制御・EOL 懸念なし。       | Material UI の完成度と省コードな表紙/目次生成。                      | 1 コンテナ完結で CI/単体配布が容易、総ディスク占有最小（2.83 GB）。 | Zensical サイトと PDF の見た目・記法を一元化可能。                                 | **Zensical の利点と案 A の高速・安定 PDF を両取り**可能。 |
| **弱み・注意点**         | 3 コンテナ管理（ただし Kroki は共有可）。                        | 2027-05 EOL、WeasyPrint SVG 制約、見出し孤立。                       | ビルド時間長（129 秒）、図表多い文書はやや遅い。                    | `mkdocs-exporter` の Zensical 対応が実験的、イメージ肥大。                         | Web と PDF でスタイル定義が別テンプレートになる。         |

---

## 7. 用途別推奨選定指針

| ユースケース                                                        | 推奨案                                           | 理由                                                                                                                             |
| :------------------------------------------------------------------ | :----------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------- |
| **変換速度・軽量性・カスタマイズ自由度・長期保守性を最優先**        | **案 A**（軽量 Python + Kroki）                  | `converter` が 433 MB・13.2 秒ビルド・変換最速（7.82 秒）。Zensical 移行や Material EOL の影響を受けず、`hooks.py` も不要。      |
| **Compose 単一コンテナ運用・CI ランナーへの単発組み込みを優先**     | **案 C**（単一コンテナ完結）                     | `kroki` 連携不要の 1 コンテナで動作し、ディスク総量も 2.83 GB と最小。社内 Kroki を立てられない環境にも最適。                    |
| **Zensical 移行を前提に、PDF の安定性と安全性を優先**               | **案 E**（Zensical Web + 案 A PDF）              | Zensical のネイティブ PDF / Kroki モジュールが成熟するまでの間も、PDF 生成は実績済みの案 A で無停止運用できる。                  |
| **Zensical 移行を前提に、Web サイトと PDF の外観統一を優先**        | **案 D**（Zensical + Kroki + `mkdocs-exporter`） | Zensical 出力 HTML をそのまま Playwright で PDF 化でき、HTML サイトと PDF のデザインを一元化できる（実験的機能である点に留意）。 |
| **既存の MkDocs 資産を即時活用して HTML 兼 PDF 出力したい**         | **案 B**（Material for MkDocs + Kroki）          | 既存エコシステムを最短で活かせる（2027-05 EOL に向けた Zensical 移行計画および `hooks.py` 方針とセットで運用）。                 |

---

## 8. Jenkins CI 連携（社内常駐 Kroki 前提の A / B / C パターン）

`agent { docker { image '...' } }` 形式で外部リポジトリを `clone` → PDF 化 → アーカイブするため、各案の `Jenkinsfile` とコンテナ側の CI 対応を整備した。

### 8.1 Jenkinsfile 一覧

| パターン | ファイル | 前提・推奨シーン |
| :--- | :--- | :--- |
| **案 A（推奨）** | [variants/a-python-kroki/Jenkinsfile](../variants/a-python-kroki/Jenkinsfile)（およびルート [Jenkinsfile](../Jenkinsfile)） | 社内常駐 Kroki（`kroki-mermaid` 連携済）へ接続し、433 MB の最軽量イメージで高速変換したい場合。 |
| **案 B** | [variants/b-mkdocs-kroki/Jenkinsfile](../variants/b-mkdocs-kroki/Jenkinsfile) | 社内常駐 Kroki を使いつつ、Material for MkDocs テーマや全 SVG 出力を使いたい場合。 |
| **案 C** | [variants/c-single-container/Jenkinsfile](../variants/c-single-container/Jenkinsfile) | 社内 Kroki が `yuzutech/kroki:latest` 単体（`kroki-mermaid` 未連携で `/mermaid/*` が HTTP 503 となる環境）や、外部サーバー非依存で完結させたい場合。 |

### 8.2 CI 実行向けに行ったコンテナ・スクリプト修正
- **`md2pdf` コマンド配置 & `--entrypoint=""` 対応**:
  - 各 `Dockerfile` に `/usr/local/bin/md2pdf`（`/app/convert.py` へのリンク）を配置し、`Jenkinsfile` の `agent { docker }` に `args '--entrypoint="" -e HOME=/tmp'` を設定して Jenkins のシェル実行と非 root UID キャッシュ書込を両立。
- **リポジトリ自動除外 & アセット選別**:
  - `.git`, `node_modules`, `__pycache__`, `.venv` 等を走査対象から除外。案 B の `copy_non_markdown_assets()` は画像拡張子のみコピーするよう最適化し、大規模リポジトリのソース/バイナリ大量コピーを防止。
- **エラー耐性オプション（`--continue-on-error`）**:
  - 外部リポジトリ内に図表構文エラーを含む `.md` が混在していても、失敗ファイルを警告ログへ残しつつ他の正常ファイルをすべて PDF 出力できるよう対応。

### 8.3 社内 `yuzutech/kroki:latest` 利用時の重要チェックポイント
- 実機検証により、`yuzutech/kroki:latest` **単体コンテナ**では PlantUML（`/plantuml/svg`）は 200 OK となる一方、Mermaid（`/mermaid/png`）は `127.0.0.1:8002 Connection refused (HTTP 503)` となることを確認済み。
- 社内 Kroki サーバーで **案 A / 案 B** を使用する場合は、`yuzutech/kroki-mermaid` コンパニオンコンテナが連携されていることを確認すること（未連携の場合は **案 C** の `Jenkinsfile` を使用する）。
