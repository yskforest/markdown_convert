# Markdown to HTML Report Generator

複数のMarkdownファイルを結合し、美しくモダンなダッシュボードスタイルのHTMLドキュメント（ダークモード対応）へ変換するPowerShellツールです。

Windows 11の標準PowerShell環境で動作し、日本語の文字化け（CP932/Shift-JIS環境下でのパーサーバグ）を完全に保護する設計となっています。

---

## 主な機能
- **複数ファイルの同時変換**: 任意の数のMarkdownファイルを結合し、1つのHTMLに出力します。
- **動的サイドバー**: ファイル名（拡張子なし）から、サイドバーのナビゲーションリンクを自動で生成します。
- **デフォルトダークテーマ**: 開いた時点で目に優しいダークモードで表示（ライトモードへの切り替えボタン付き）。
- **文字化け保護**: PowerShellがマルチバイトの Shift-JIS環境で実行されても、HTML・JavaScript内の日本語が文字化けしないエンティティ参照化を採用。
- **2種類の実装パターンを同梱**: 外部ライブラリを一切使わないオフライン版（ピュアPowerShell）と、高度なパースが可能なOSS/CDN版（marked.js）を用意。

---

## クイックリファレンス (Quick Reference)

### 1. オフライン版 (OSS不使用) の実行
外部ライブラリを一切ロードしないため、セキュリティが厳しい環境や完全オフライン環境で動作します。

```powershell
# 複数ファイルを指定してダッシュボードを生成（デフォルトタイトル）
powershell -ExecutionPolicy Bypass -Command "& { .\convert.ps1 -InputPaths '.\sample\summary.md', '.\sample\issues.md' }"

# カスタムタイトルとカスタム出力ファイルを指定
powershell -ExecutionPolicy Bypass -Command "& { .\convert.ps1 -InputPaths '.\sample\summary.md', '.\sample\issues.md' -Title 'PR Review' -OutputPath '.\pr_report.html' }"

# ワイルドカードを使用して指定ディレクトリ内のすべてのmdファイルを変換
powershell -ExecutionPolicy Bypass -Command "& { .\convert.ps1 -InputPaths '.\sample\*.md' -Title 'All Docs' }"
```

### 2. OSS版 (marked.js/highlight.js) の実行
ブラウザ表示時にCDNからオープンソースライブラリを読み込み、完全なMarkdownパースと各種プログラミング言語の高度なシンタックスハイライトを行います。

```powershell
# 複数ファイルを指定して実行
powershell -ExecutionPolicy Bypass -File .\convert_oss.ps1 -SummaryPath .\sample\summary.md -IssuesPath .\sample\issues.md -OutputPath .\report_oss.html
```

---

## コマンドライン引数 (convert.ps1)

| パラメータ | 型 | 必須 | デフォルト値 | 説明 |
| :--- | :--- | :--- | :--- | :--- |
| `-InputPaths` | `string[]` | **はい** | - | 変換するMarkdownファイルのパス（複数指定可、ワイルドカード可）。 |
| `-Title` | `string` | いいえ | `"HTML Report"` | HTMLドキュメントのタイトル（ブラウザタブ名、ヘッダーに表示）。 |
| `-OutputPath` | `string` | いいえ | `"report.html"` | 出力されるHTMLファイル名。 |

---

## ディレクトリ構成の例

```text
x:/code/anti_test/
├── convert.ps1       # オフライン版 (OSS不使用) スクリプト
├── convert_oss.ps1   # OSS版 (marked.js/highlight.js) スクリプト
├── sample/           # サンプルMarkdownディレクトリ
│   ├── summary.md        # サンプルMD: PRの概要
│   ├── issues.md         # サンプルMD: 指摘事項一覧
│   └── additional_notes.md# サンプルMD: 追加メモ
└── report.html       # 生成されたHTMLダッシュボード
```

---

## 変換されるMarkdown記法の対応一覧 (convert.ps1)

- **見出し**: `# h1`, `## h2`, `### h3`
- **リスト**: 箇条書き (`-` / `*`)
- **チェックボックス**: `- [ ]` 未チェック, `- [x]` チェック済み
- **文字装飾**: **太字** (`**text**`), インラインコード (`` `code` ``)
- **コードブロック**: ` ```typescript ... ``` ` (簡易シンタックスハイライト付き)
- **引用**: `>` による引用文
- **リンク**: `[テキスト](URL)`
- **その他**: 水平線 (`---`)
