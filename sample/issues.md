# 指摘事項・改善点まとめ

レビュー中に確認された問題点と、本PR完了までに修正が必要な指摘事項の一覧です。

## 優先度：高 (Must Fix)

### 1. ログ出力時のパスワード漏洩の危険性
`src/auth/auth.service.ts` の 45行目付近で、ログイン失敗時にリクエストボディ（パスワード生値を含む）をそのまま `console.warn` で出力しています。本番環境のログにパスワードが出力されるリスクがあるため、マスク処理を徹底するか、ログ出力を抑止してください。

```typescript
// 指摘箇所
console.warn(`Login failed for user: ${dto.username} with payload:`, dto);

// 改善案
console.warn(`Login failed for user: ${dto.username} (Password was masked)`);
```

### 2. 環境変数のハードコーディング
JWTトークンの有効期限（`expiresIn`）がコード内に `'1h'` としてハードコーディングされています。環境や要件に応じて変更できるよう、設定ファイル（`.env` 等）から読み込むように変更してください。

---

## 優先度：中 (Should Fix)

### 3. 未使用のインポート
`src/middleware/auth.middleware.ts` 内でインポートされている `jwt` ライブラリ（12行目）が使用されていません。不要なインポートは削除してコードをクリーンに保ちましょう。

- [ ] `jwt` のインポート文を削除する

---

## 優先度：低 (Nice to Have)

### 4. ドキュメントコメントの更新
`AuthService.validateUser` メソッドの挙動が変更されましたが、JSDocコメントの内容が以前の仕様（例外スロー時の説明など）のままになっています。最新の仕様に合わせて修正することを推奨します。
