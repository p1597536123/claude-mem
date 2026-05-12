# OpenAI-Compatible Provider 修復交接

## 背景

本輪變更讓 `~/.claude-mem/settings.json` 可直接設定 vLLM / OpenAI Chat Completions-compatible 服務，不再只支援 `claude`、`gemini`、`openrouter`。

實測 runtime 設定：

```json
{
  "CLAUDE_MEM_PROVIDER": "openai",
  "CLAUDE_MEM_OPENAI_BASE_URL": "http://vllm.phison.com/gpt-oss-120b/v1/chat/completions",
  "CLAUDE_MEM_OPENAI_MODEL": "openai/gpt-oss-120b",
  "CLAUDE_MEM_OPENAI_API_KEY": ""
}
```

原本 worker port `37778` 被不健康 listener 卡住，臨時改用 `37779`。`/api/health` 已確認 worker 讀到 `provider: openai`。

## 主要程式碼變更

### Provider 核心

- 新增 `[src/services/worker/OpenAICompatibleProvider.ts](../src/services/worker/OpenAICompatibleProvider.ts)`。
- 支援 `.../v1` 與完整 `.../v1/chat/completions` URL normalization。
- 支援空 API key；只有非空時才送 `Authorization: Bearer ...`。
- 沿用 OpenRouter 類似的多輪 conversation、retry、token usage logging、context truncation。
- 新增 OpenAI-compatible error classifier，分類 429、401/403、400/404、5xx、network error。

### Worker 路由

- `[src/services/worker-service.ts](../src/services/worker-service.ts)`
  - 建立 `openAIAgent`。
  - `/api/health` 的 `ai.provider` 可回 `openai`。
  - dispatch error classifier 支援 `classifyOpenAICompatibleError()`。

- `[src/services/worker/http/routes/SessionRoutes.ts](../src/services/worker/http/routes/SessionRoutes.ts)`
  - provider union 擴充為 `claude | gemini | openrouter | openai`。
  - `openai` 被選中時強制走 `OpenAICompatibleProvider`。
  - 若 base URL/model 缺失，會明確報錯，不會靜默 fallback 到 Claude。

- `[src/services/worker-types.ts](../src/services/worker-types.ts)`
  - `currentProvider` 加入 `openai`。

### Settings 與 UI

- `[src/shared/SettingsDefaultsManager.ts](../src/shared/SettingsDefaultsManager.ts)`
  - 新增 `CLAUDE_MEM_OPENAI_BASE_URL`、`CLAUDE_MEM_OPENAI_API_KEY`、`CLAUDE_MEM_OPENAI_MODEL`、`CLAUDE_MEM_OPENAI_MAX_CONTEXT_MESSAGES`、`CLAUDE_MEM_OPENAI_MAX_TOKENS`。

- `[src/shared/EnvManager.ts](../src/shared/EnvManager.ts)`
  - `ClaudeMemEnv` 加入 `OPENAI_API_KEY`。
  - `.env` loading/saving 與 isolated env injection 支援 `OPENAI_API_KEY`。

- `[src/services/worker/http/routes/SettingsRoutes.ts](../src/services/worker/http/routes/SettingsRoutes.ts)`
  - `CLAUDE_MEM_PROVIDER` 允許 `openai`。
  - settings API 可保存 OpenAI-compatible keys。
  - 驗證 OpenAI base URL 必須是 `http` 或 `https`。

- `[src/ui/viewer/components/ContextSettingsModal.tsx](../src/ui/viewer/components/ContextSettingsModal.tsx)`
  - Provider 下拉新增 `OpenAI-compatible (vLLM/local)`。
  - 新增 Base URL、Model、API Key optional 欄位。

- `[src/ui/viewer/constants/settings.ts](../src/ui/viewer/constants/settings.ts)`、`[src/ui/viewer/hooks/useSettings.ts](../src/ui/viewer/hooks/useSettings.ts)`、`[src/ui/viewer/types.ts](../src/ui/viewer/types.ts)`
  - 補齊 UI defaults、loading、types。

### 文件、測試與 build output

- `[cursor-hooks/STANDALONE-SETUP.md](../cursor-hooks/STANDALONE-SETUP.md)`
  - 新增 OpenAI-compatible / vLLM 選項。
  - Windows 範例改成 vLLM provider。

- `[docs/public/configuration.mdx](public/configuration.mdx)`
  - `CLAUDE_MEM_PROVIDER` 文件加入 `openai`。
  - 新增 OpenAI-compatible settings 表格與 JSON 範例。

- `[tests/worker/provider-classifiers.test.ts](../tests/worker/provider-classifiers.test.ts)`
  - 覆蓋 URL normalization、network error、401 classification。

- `[tests/shared/settings-defaults-manager.test.ts](../tests/shared/settings-defaults-manager.test.ts)`
  - 檢查 defaults 包含 OpenAI-compatible keys。
  - 修正既有 `CLAUDE_MEM_MODEL` 預期為 `claude-haiku-4-5-20251001`。

- `bun run build` 重產 `plugin/scripts/*.cjs` 與 `plugin/ui/viewer-bundle.js`。這些是 build output，不建議手改。

## 驗證結果

通過：

- `bun test tests/worker/provider-classifiers.test.ts tests/shared/settings-defaults-manager.test.ts`：64 pass。
- `bun run build`：成功。
- `ReadLints`：修改過的 TypeScript/TSX 測試無 linter errors。
- worker `/api/health`：`status: ok`，`ai.provider: openai`。
- log 顯示 vLLM provider 可用：

```text
[SDK] OpenAI-compatible API usage {model=openai/gpt-oss-120b, ...}
```

未完全通過：

- `bun run typecheck`
  - 先被 TypeScript 6 的 `moduleResolution=node10` deprecation 擋住。
  - 加 `--ignoreDeprecations 6.0` 後仍有多個既有不相關 type errors。
  - 本次新增的 `OPENAI_API_KEY` 型別錯誤已修掉。

## 目前實測問題

### 1. Chroma SSL 憑證錯誤

log 反覆出現：

```text
[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate in certificate chain
```

影響 `chroma_add_documents`、`chroma_query_documents`、Chroma watermark advance 與 semantic search。`.specstory` 既有紀錄指出，這不是 `CLAUDE_MEM_CHROMA_SSL=false` 能解決的問題；local persistent Chroma 仍可能在 Python embedding / HTTP client 層碰到企業或自簽 CA。

修復方向：讓 Python subprocess 讀到正確 CA bundle，例如 `SSL_CERT_FILE` / `REQUESTS_CA_BUNDLE` 指向含企業 root CA 的 PEM。

相關歷史：

- `[.specstory/history/2026-05-07_05-30-07Z-memsearch-ssl-certificate-issue.md](../.specstory/history/2026-05-07_05-30-07Z-memsearch-ssl-certificate-issue.md)`
- `[.specstory/history/2026-05-07_08-17-42Z-ssl-certificate-issue-in-claude-mem.md](../.specstory/history/2026-05-07_08-17-42Z-ssl-certificate-issue-in-claude-mem.md)`

### 2. MCP `search` tool timeout

直接 HTTP 搜尋可成功：

```text
GET http://127.0.0.1:37779/api/search?query=openai%20provider%20vllm&limit=3
```

但 MCP tool `search` 兩次都 45 秒逾時：

```text
Error calling Worker API: Request timed out after 45000ms
```

log 中同時可看到：

```text
[SYSTEM] ← Worker API error {endpoint=/api/search} Request timed out after 45000ms
```

初步判斷 MCP wrapper 路徑和 Chroma timeout 疊加後不穩；HTTP `/api/search` 本身可回應。

### 3. Worker stop/restart 在 Windows 上不穩

原本 worker port `37778` 出現 listener 不健康：

- `restart` / `stop` 指令卡住。
- 背景 task 最後 exit code `4294967295`。
- `37778` 顯示 listen，但 `taskkill /PID` 找不到 process。

臨時處理：`CLAUDE_MEM_WORKER_PORT=37779`，且 `37779` worker 可正常 health/readiness。

### 4. vLLM 偶發空回應

log 有一次：

```text
[SDK] Empty response from OpenAI-compatible provider
[PARSER] OpenAICompatible returned non-XML/empty response — ignoring queued batch
```

其他多次 OpenAI-compatible API usage 成功。初步判斷 vLLM endpoint 可用，但偶發回空內容或內容不符合 XML observation 格式。

## 後續修復建議順序

1. 先修 Chroma SSL / CA bundle。
   - 這是 semantic search、sync、MCP search timeout 的共同根因。
   - Windows 需要確認 `C:\Users\frank_liu\.claude-mem\combined_certs.pem` 是否存在且被 `ChromaMcpManager` 傳給 `uvx` subprocess。

2. 修 worker stop/restart recovery。
   - 避免 port zombie 導致後續測試必須換 port。
   - 增加 Windows port owner / pid mismatch 的診斷與清理策略。

3. 修 MCP search timeout。
   - 先確認修完 Chroma SSL 後是否仍 timeout。
   - 若仍 timeout，檢查 MCP server 對 worker `/api/search` 的 timeout、HTTP keepalive、錯誤傳遞與 fallback 時間。

4. 強化 OpenAI-compatible provider。
   - empty response retry。
   - log finish_reason。
   - 記錄空 response 的 choices/error 摘要。
   - 可考慮抽出 OpenRouter / OpenAI 共用 Chat Completions client，減少重複。

## 快速驗證指令

```powershell
curl.exe -sS --max-time 10 http://127.0.0.1:37779/api/health
curl.exe -sS --max-time 15 "http://127.0.0.1:37779/api/search?query=openai%20provider%20vllm&limit=3"
```

```bash
bun test tests/worker/provider-classifiers.test.ts tests/shared/settings-defaults-manager.test.ts
bun run build
bun run typecheck
```

若遇到 TypeScript 6 deprecation，可先用：

```bash
bun x tsc --noEmit --ignoreDeprecations 6.0
bun x tsc --noEmit -p src/ui/viewer/tsconfig.json --ignoreDeprecations 6.0
```

## 注意事項

- `.specstory/`、`.vscode/`、`chroma-mcp/` 目前是 untracked，且有些路徑同時出現 `/` 與 `\` 版本。提交前要先決定是否納入，避免把歷史或本機 fork 不小心一起 commit。
- `[src/services/sync/ChromaMcpManager.ts](../src/services/sync/ChromaMcpManager.ts)` 在本輪開始前已是 modified，包含 local path / Chroma 相關改動；若要修 SSL，先確認這些變更是否來自使用者並保留。
- `C:\Users\frank_liu\.claude-mem\settings.json` 是本機 runtime 設定，不在 repo 中；目前已被改為 `openai` provider 與 port `37779`。
