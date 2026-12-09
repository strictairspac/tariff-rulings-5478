# 变更发布

导入采用按记录单调递增的序列号。同序列重放只允许内容完全相同。撤回使用 withdrawn=true。
把一页的 ceiling 和返回的 after 带到下一页，可以稳定遍历一次相同的草稿输入区间。

线上返回 generation、revision 和 snapshot，可复核实际使用的发布、策略和文档快照。
预览在同一事务上读取草稿输入和策略。发布可以比较 expected_high_water、expected_checksum 或 expected_preview_checksum。
同时指定 examples 和 require_match=true 时，发布要求每条业务样例命中预期首条结果。
发生写竞争时，先读当前发布，再由操作人决定是否重新提交。

回滚使用目标历史版本的成员范围，在里面使用现行记录和现行策略。已撤回的数据继续保持撤回。

可观察查询把命中结果挂到当时的 generation。回执只接受实际曝光的条目及同一身份，重复事件计一次。

如果导入草稿或回滚后的在线成员范围与输入不一致，业务操作返回版本冲突。发布员明确发布后，业务操作才会继续。

## 版本回执

每次换版后，版本回看（`GET /v1/releases`，或 `python3 -m app releases`）为每条发布附一张回执；
`GET /v1/receipts?generation=N` 与 `python3 -m app receipt N` 单独回读同一条回执。

- 一个发布的本批范围是 `(parent.high_water, this.high_water]`，相邻发布的本批范围互不重叠，所有批次的变更恰好覆盖整条变更日志一次。
- `released_versions` 是本批中真正进入该版本的非撤回变更：其 `(sequence, body)` 与 `release_documents` 里该发布物化的版本完全一致。
- `intermediate_drafts` 是本批中其余非撤回变更，即发布前被后写覆盖、没有进版的中间稿。
- `withdrawn` 单列，既不算带出也不算中间稿。
- 因此 `released_versions + intermediate_drafts == non_withdrawn`，其中 `non_withdrawn = batch_changes - withdrawn`；回执自带 `balanced` 布尔值。
- 重新登记回原内容是一条新的变更（新 sequence），计为带出的新版本；同批内更早的那条变更仍计为中间稿。
- 回执只从 `changes`、`release_documents` 和 `releases` 读取，不读取 `documents` 头表，因此旧版本在后续发布之后仍能按同一口径回读，结果不变。
- 回读不加写锁、不落盘：与换版并发时只会看到某一次完整换版的结果；换版失败时原回执保持原样；重复回读不会新增回执或版本。

验收基线：30 万条变更、12 个发布时，单条回执回读在 10 秒和 256 MiB 以内（测试 `tests/test_receipts.py::ReceiptScaleTests` 覆盖）。
