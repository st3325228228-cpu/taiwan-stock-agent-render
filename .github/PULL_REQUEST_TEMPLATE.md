## 這個 PR 做什麼

<!-- 一句話說明目的，並連到對應 issue：Closes #123 -->

Closes #

## 變更內容

-
-

## 驗證方式

<!-- 貼上實際執行的指令與結果，不要只寫「測試通過」 -->

```bash
make lint
make typecheck
make test
```

- [ ] `make lint` 通過
- [ ] `make typecheck` 通過
- [ ] `make test` 通過（新功能附測試）
- [ ] 行為有變更時，更新 README 或 `docs/`

## 效能與成本

<!-- 有動到 I/O、prompt 或資料庫時填寫；沒有就寫「無」 -->

| 指標 | 這個 PR 之前 | 之後 | 量測方式 |
|---|---:|---:|---|
| P95 延遲 | | | `make bench-real` |
| 外部呼叫次數 | | | `bench/baseline-real.json` |
| prompt tokens | | | `docs/baseline.md` |

## 風險與回滾

<!-- 可能影響的服務、資料或使用者行為；如何回滾 -->

-
