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
│   ├── c-single-container/        # 案 C: 単一 Dockerfile 完結構成（次フェーズ）
│   └── a-python-kroki/            # 案 A: 軽量 Python (WeasyPrint) + Kroki（次フェーズ）
├── convert.ps1                    # 既存 HTML 版（オフライン PowerShell）
└── convert_oss.ps1                # 既存 HTML 版（CDN/OSS PowerShell）
```

### 1.1 全案共通の入出力・動作仕様

| 項目 | 仕様 |
| :--- | :--- |
| **実行定義** | マルチコンテナ・単一コンテナを問わず `compose.yml` を配置し、`docker compose run --rm converter` で実行する。 |
| **出力単位（初期デフォルト）** | `CONVERT_MODE=per-file`：入力ディレクトリ内の各 `.md` ファイルごとに `<stem>.pdf` を出力する。 |
| **結合拡張性** | `CONVERT_MODE=merge`（または `--mode merge`）：複数 `.md` を 1 つの PDF（`combined.pdf` 等）へ結合出力できる構造を最初から備える。 |
| **メタデータ・OKF 対応** | YAML Front Matter（標準および **OKF: Open Knowledge Format** の `type`, `description`, `tags`, `generated`, `sources`, `status` 等）を寛容（Forgiving Consumer）に解析し、表紙・メタ情報ボックスへ反映。`[[wiki-link]]` や未解決リンクも安全に処理する。 |
| **余白・コンテンツ領域** | A4 縦で上下 `12mm`・左右 `10mm` の狭余白とし、ヘッダー・フッターをコンパクトに抑えて本文・図表の描画領域（約 `190mm x 273mm`）を広く確保する。 |
| **ファイル権限（NFR-06）** | `compose.yml` の `user: "${HOST_UID:-1000}:${HOST_GID:-1000}"` により、生成 PDF をホストユーザー所有で出力する。 |
| **オフライン完結性** | イメージ構築完了後は外部 CDN・外部フォント・外部図表 API へ通信せず完結する。 |

---

## 2. 案 B: Material for MkDocs + Kroki（実装済）

### 2.1 コンポーネント構成

```mermaid
flowchart LR
    IN["ホスト入力ボリューム (../../sample -> /input:ro)"] --> CONV["converter コンテナ (Python 3.14 + mkdocs-material + mkdocs-to-pdf + mkdocs-kroki-plugin + M PLUS)"]
    CONV -- "HTTP POST /plantuml/svg, /mermaid/png" --> KROKI["kroki コンテナ (yuzutech/kroki)"]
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
        MkDocs->>Kroki: POST /mermaid/png, POST /plantuml/svg
        Kroki-->>MkDocs: 画像データ返却（ローカル埋め込み）
        MkDocs->>MkDocs: WeasyPrint で表紙 + 目次 + 本文 + しおり PDF 生成
        Script->>Script: /output/<stem>.pdf へコピー
    end
    Script-->>User: 完了ログ + 終了コード 0
```

### 2.3 主要な設計判断と工夫
- **Mermaid PNG / PlantUML SVG ハイブリッド出力（`KROKI_FORMAT=auto`）**:
  - Mermaid の Flowchart 等は SVG 内部に `<foreignObject>` を使用するため、WeasyPrint で直接 SVG 描画するとラベル文字が欠落しやすい。
  - `mkdocs-kroki-plugin` の `file_types: ["svg"]` + `file_type_overrides: {"mermaid": "png"}` を用いることで、**PlantUML は検索可能なベクター SVG**、**Mermaid は日本語崩れのない PNG** として安定描画している。
- **完全オフライン設定**:
  - `theme.font: false` を指定して Material テーマによる Google Fonts 外部取得を無効化。
  - コンテナ内に `fonts-mplus`（`M PLUS 1` / `M PLUS 1 Code`）・`fonts-dejavu-core` を同梱し、公式 `yuzutech/kroki` / `yuzutech/kroki-mermaid` に同梱済みの Noto CJK フォントと合わせて日本語完全対応を実現（`fonts-noto-cjk` 比でイメージ約 57 MB・文書 PDF 約 45〜54% 軽量化）。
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

---

## 3. 案 C / 案 A（実装予定）

- **案 C（`variants/c-single-container/`）**: 単一 `Dockerfile` + `compose.yml`（1 コンテナ）で Markdown 変換・Mermaid/PlantUML レンダリング・PDF 生成まで完結する構成（次フェーズ実装予定）。
- **案 A（`variants/a-python-kroki/`）**: Python + WeasyPrint による最小自作 HTML/CSS パイプライン + Kroki 構成（案 C の後に実装予定）。

---

## 4. 実装比較マトリクス（順次更新）

| 比較項目 | 案 B: Material for MkDocs + Kroki | 案 C: 単一コンテナ完結 | 案 A: 軽量 Python + Kroki |
| :--- | :--- | :--- | :--- |
| **ステータス** | 実装・検証完了 | 未実装（次） | 未実装 |
| **コンテナ数** | 3（`converter`, `kroki`, `mermaid`） | 1（予定） | 3（予定） |
| **依存パッケージ指定** | `requirements.txt` 3 行（バージョン指定なし最新版） | 計測予定 | 計測予定 |
| **イメージ合計サイズ（実測）** | 約 6.31 GB（`converter` 664 MB + `kroki` 3.94 GB + `kroki-mermaid` 1.71 GB） | 計測予定 | 計測予定 |
| **初回ビルド時間（converter）** | 約 40 秒（キャッシュ時 約 1 秒） | 計測予定 | 計測予定 |
| **変換速度（5 ファイル `per-file`）** | **9.20 秒**（18 図入り 15 頁 `architecture_diagrams.md`: 3.50 秒、OKF サンプル: 1.81 秒） | 計測予定 | 計測予定 |
| **変換速度（結合 `merge`）** | **2.41 秒**（4 ファイル検証時） | 計測予定 | 計測予定 |
| **表紙・目次・ページ番号・しおり** | ◎ `mkdocs-to-pdf` 標準で高精度生成（`/Outlines`, `/Annots` 確認済） | 検証予定 | 検証予定 |
| **Mermaid / PlantUML 日本語** | ◎ 18 図種（複雑図・スイムレーン・並行状態・ER・Gantt・MindMap・WBS 等）すべて鮮明（Mermaid: PNG, PlantUML: ベクター SVG） | 検証予定 | 検証予定 |
| **OKF フォーマット対応** | ◎ Front Matter・未知フィールド寛容・Wiki リンク・未解決リンクすべて正常処理 | 検証予定 | 検証予定 |
| **強み** | Material の洗練された UI・`mkdocs-to-pdf` による省コードな表紙/目次生成・3 パッケージのみの簡潔な `requirements.txt`。 | 検証予定 | 検証予定 |
| **弱み・注意点** | (1) Kroki 含めイメージ合計が大きい（6 GB 超）。(2) Material for MkDocs が **2027-05-05 EOL 予告**。(3) WeasyPrint 70 は巨大図表の `max-height` 超過で後続を打ち切るため上限調整が必須。(4) プラグイン生成 DOM の都合上、大きい図表直前の見出し（`h3`）が前ページ下部に孤立しやすい。 | 検証予定 | 検証予定 |
