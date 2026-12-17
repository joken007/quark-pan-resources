# 女星图集 Telegram 发布流水线

把女星高清时尚图集发布到 Telegram 公开频道 [@nuxingtuji](https://t.me/nuxingtuji)。
发布层跑在 GitHub Actions，24 小时不间断，电脑关机也能发。
**GitHub 不保存内容，只做台账；TG 频道做永久保存。**

## 架构

- `main` 分支只留：`.github/workflows/actress-tg.yml`、`actress-tg/publish.py`、
  本 README、`actress-tg/ledger.json`（台账）。
- 台账只记发了什么：photo_id / 人物 / 造型标签 / TG message_id / 发送时间 / 图片 sha256。
  不存图片、不存图片直链。已发按 photo_id + sha256 双重去重，永不重发；
  失败不进台账，下次自动重试。
- 待发队列在临时分支 `actress-tg-queue`（每批一个孤儿提交，含 queue.json 和
  无直链图的压缩文件）。workflow 从该分支读队列发图，发完把台账 commit 回 main，
  队列发空后把临时分支 force 重置为空提交。main 历史里没有队列和图片。

## 怎么触发

- **随时手动发**：仓库 Actions 页 → `actress-tg publish` → Run workflow。
  可填 `max_albums`（本次最多发几条相册，0 = 全部待发）、`dry_run`（只看计划不发帖）。
- **自动发**：每 30 分钟 schedule 自动扫队列，有待发就发。
- **新图入队即发**：往 `actress-tg-queue` 分支 push 新队列时立即触发。

## 必须先加的 Secret（只做一次）

仓库 **Settings → Secrets and variables → Actions → New repository secret**：

- Name：`TG_BOT_TOKEN`
- Value：BotFather 给专门机器人 @nuxingtuji_bot 的 token（本人粘贴，不要发到聊天或写进仓库）

没加 secret 时 workflow 会跳过发布并在日志里提示，不会报错刷屏。

## 说明

- 机器人 @nuxingtuji_bot 须保持频道管理员且有发帖权限。
- publish.py 按人分组相册（最多 10 张/条），caption 为 `#人名 #造型标签`，
  超大图转 JPEG 长边 2560，相册间隔 4 秒，429 按 retry_after 等待重试，
  单张下载失败跳过并记录、不阻塞整批。
- schedule 在公开仓 60 天无活动后会被 GitHub 自动停用，手动 Run workflow 或 push 队列即可恢复。
- 原图保存在图集空间，频道是永久保存/观看层；只收公开渠道正常时尚内容。
