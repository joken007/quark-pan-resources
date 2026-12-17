# 女星图集 Telegram 发布流水线

把女星高清时尚图集发布到 Telegram 公开频道 [@nuxingtuji](https://t.me/nuxingtuji)。
发布层跑在 GitHub Actions，24 小时不间断，电脑关机也能发。

## 怎么触发

- **随时手动发**：仓库 Actions 页 → `actress-tg publish` → Run workflow。
  可填 `max_albums`（本次最多发几条相册，0 = 全部待发）、`dry_run`（只看计划不发帖）。
- **自动发**：每 30 分钟 schedule 自动扫一遍队列，有待发就发。
- **新图入队即发**：`actress-tg/queue.json` 有更新 push 时立即触发。

## 必须先加的 Secret（只做一次）

仓库 **Settings → Secrets and variables → Actions → New repository secret**：

- Name：`TG_BOT_TOKEN`
- Value：BotFather 给专门机器人 @nuxingtuji_bot 的 token（本人粘贴，不要发到聊天或写进仓库）

没加 secret 时 workflow 会跳过发布并在日志里提示，不会报错刷屏。

## 文件

- `queue.json`：待发队列（photo_id / 人物 / 造型标签 / 图片直链或仓内文件路径）。
  新图往 `photos` 数组追加即可，photo_id 全局唯一、只增不改。
- `ledger.json`：已发台账，publish 成功后由 workflow 自动回写 commit。
  已发的 photo_id 永不重发；失败的记在 `failed` 里，下轮自动重试。
- `photos/<id>.jpg`：没有公开直链的图，压缩版（长边 2560 JPEG）直接放仓内。
- `publish.py`：发布脚本。按人分组相册（最多 10 张/条），caption 为 `#人名 #造型标签`，
  超大图下载后转 JPEG 长边 2560，相册间隔 4 秒，429 按 retry_after 等待重试，
  单张下载失败跳过并记录、不阻塞整批。

## 说明

- 机器人 @nuxingtuji_bot 须保持频道管理员且有发帖权限。
- schedule 在公开仓 60 天无活动后会被 GitHub 自动停用，手动 Run workflow 或 push 队列即可恢复。
- 原图保存在图集空间，频道是观看/分发层；只收公开渠道正常时尚内容。
