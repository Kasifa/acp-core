# ACP Core 中文指南

**[直接下载 ACP Link，已包含 Core 看板](https://github.com/Kasifa/acp-link/releases/latest)**

选择对应系统的压缩包，解压后打开 `acp-link`，Windows 打开 `acp-link.exe`。浏览器会自动打开看板。点击 **Claim task** 认领，再点 **Run locally** 运行本地检查。核对结果后切换到 Reviewer 评审，再切换到 Requester 验收。个人版默认在本机保存任务，一个人可切换全部角色。内置检查不需要配置模型或安装 Python。详见[启动说明](https://github.com/Kasifa/acp-link/blob/main/QUICKSTART.md)。

ACP Core 是一个在本机运行的人机协作看板。成员认领任务后，可以自己执行，也可以把单个任务委派给 Agent。交付时必须写明结果、验证过程和依据。独立评审人检查交付物，发起人最后决定是否验收。

[项目首页](../README.md) · [接口说明](api.md) · [示例 Agent](../examples/README.md)

![使用合成任务演示独立评审](board.png)

## 从源码运行独立的 Core 服务

使用 Python 3.11 或更高版本，在项目根目录运行以下命令。无需安装依赖、启动外部数据库或配置模型密钥。

```sh
python -m acp_core demo
```

打开终端打印的完整链接。演示链接允许切换所有角色，请勿分享。端口被占用时可追加 `--port 0` 自动选择空闲端口。页面刷新后需重新打开终端里的完整链接。

1. 右上角切换到 **Maker**，打开 **Check release notes**，点击 **Claim task** 认领，再点 **Delegate to agent** 并确认。
2. 在另一个终端执行 `python examples/check_notes.py --port 8765`。如果端口不同，以界面显示的命令为准。在隐藏输入提示中粘贴任务令牌。
3. 示例会检查更新说明的章节、空白条目、重复条目和未完成标记，提交检查结果及正文摘要。切换到 **Reviewer**，核对结果后选择 **Approve** 通过或 **Request changes** 退回。退回后需重新委派，原交付记录仍可查阅。
4. 通过后切换到 **Requester**，点击 **Accept delivery** 验收。可以在 **Activity** 里核对每一步的操作者与时间。

只想体验人工流程时，可用 **Maker** 认领 **Draft the import guide**，选择 **Submit delivery**，填写成果、验证过程和证据。评审人须独立于发起人和负责人。

演示使用临时数据库和合成数据，按 Ctrl+C 结束后清除。如需保留数据，按[持久工作区说明](../README.md#keep-a-workspace)在仓库外创建私有数据库和成员，保管好每个命令打印的凭据。

## 协作规则

- 匹配技能、仓库和在办任务量只产生建议。认领成功后才确定负责人。多人同时认领同一版本，只有一人成功。
- 一次委派只覆盖一项任务，有效期 30 分钟。更换令牌、退回修改、释放任务、进入终态或轮换负责人凭据都会使旧委派失效。
- Agent 可以提问、提交带依据的结果或报告失败。任务文本作为数据处理。示例不会运行文本里的命令或打开其中的链接。
- 任务、事件和幂等回执在同一事务中提交。网络中断时，同一身份使用原请求和原幂等键查询结果。

本项目独立实现了 ACP 的任务协作流程。它适合本地试用和开发接入，仅监听回环地址，同一工作区的人工成员可以查看所有任务。现有版本没有企业身份目录、聊天连接器、代码仓库写入、模型调用或自动部署。请勿把服务暴露到公网。

运行 `python -m unittest discover -v` 可以在临时工作区验证流程。[安全说明](../SECURITY.md)与[许可证](../LICENSE)随源码提供。
