# 新机准备和登录接续

适用于首次安装或从完整技能包恢复的 Windows 电脑。Chromium 浏览器中既有的账户登录由该浏览器使用。不同操作系统先按官方说明选择工具，剪映桌面验证以该系统实际提供的客户端为准。

在新电脑尚未安装技能时，把迁移 ZIP 附到 Codex 对话，说「安装这个校园动画技能，然后做〈学校名〉」。助手在工作区解压，按实际路径读取 `campus-anime-film/SKILL.md`，安装到个人技能入口，并在这条对话继续。刚补装的 BrowserSkill 也可先按实际路径读取完整 `SKILL.md`，无需等当前会话的可用技能列表刷新。

## 先补齐运行环境

1. 将 GitHub 仓库或下载解压后的整个 `campus-anime-film` 文件夹装入个人 Codex 技能目录。Windows 常用 `%USERPROFILE%/.codex/skills`，macOS 或 Linux 常用 `~/.codex/skills`，先查当前环境的实际技能目录。如果用户选择实际文件放在别处，在发现目录内建同名符号链接或 Windows 目录联接。安装时核对 `SKILL.md`、`references`、`runtime`、`scripts`，避免覆盖已有同名技能的自定义文件。
2. 检查 `node --version`、`npm --version`（Windows 可用 `npm.cmd`）、`python --version`、`ffmpeg -version`、`ffprobe -version` 和可用的 Chrome 或 Edge。需要 Node.js LTS、Python 3.10+、能编码 libx264 的 FFmpeg 与 FFprobe。在本机允许安装时，只补缺项。可以用 `winget show --exact --id ID --source winget` 核对 `OpenJS.NodeJS.LTS`、`Python.Python.3.13`、`Gyan.FFmpeg` 或 `Google.Chrome`，再按相同 ID 使用 `winget install`。缺少 WinGet 或不支持该平台时用官方安装源。安装后在新进程验证实际命令路径和版本。已有合适浏览器时沿用其安装和扩展。宿主需要安装授权时用宿主批准流程，接着做不依赖安装的资料查证。[WinGet 安装命令](https://learn.microsoft.com/windows/package-manager/winget/install) · [Node.js](https://nodejs.org/en/download) · [Python](https://www.python.org/downloads/) · [FFmpeg](https://ffmpeg.org/download.html)
3. 将 `runtime` 复制到可写工作区，运行 `npm ci --ignore-scripts --no-audit --no-fund` 安装锁定依赖。用当前学校第一条有效分镜及素材运行 `render.mjs --check`，并渲染几个实际帧以验证浏览器回环、中文路径和输出。宿主限制导致回环不可用时，用本机逐帧合成或剪辑工具输出同规格静音画面，先渲染运动片段核对。用 FFmpeg 封装交付 MP4。需要剪映草稿时，按实际系统补装官方客户端，再从其设置或现有工程确定草稿根目录。若 `jianying-editor` 缺少或不兼容，可用内置的 `build_draft.py --draft-backend native --draft-root ROOT` 完成草稿。[剪映官网下载](https://www.capcut.cn/)
4. `agent-reach` 和 `jianying-effect-recreation` 已安装时复用。缺少 `agent-reach` 时用宿主网页搜索取校方来源。缺少 `jianying-effect-recreation` 时用随包帧级表和 FFmpeg 抽帧对照。图像创作使用宿主可用的图像生成或编辑能力，逐镜核验关键地标。缺少图像生成时，可用有权使用的校园照片做调色和局部合成，并在交付中说明画面来源。只有能实际运行的渠道才记为已验证。

## 连接和验证 BrowserSkill

先用已有素材和公开来源盘点大景别镜头。只在学校全景、地标全貌、操场或活动广角缺独立机位，继续剪会出现重复画面，或用户明确指定小红书时，才进入下面的流程。素材已够时直接排片。

1. 有现成 BrowserSkill 时保留其安装和浏览器配置。Windows x64 下运行 `scripts/prepare_browser.ps1` 探查 CLI 与个人技能入口。缺项时由助手以 `-InstallMissing` 运行。脚本从匹配的官方发布源获取工具和完整技能。已有 `bsk` 优先复用，缺少 CLI 时装已验证的 Windows x64 版本。返回的 `cli_path` 可在新的 shell 直接执行，无需修改全局 PATH。若机器使用其他发现目录，传 `-DiscoveryRoot`。Windows ARM、macOS 或 Linux 按官方安装指南实际补装并验证匹配的 CLI 与 Codex 技能。采用用户已有发现入口，用户指定实际安装位置时按其约定保存，先核对已有自定义版本。[BrowserSkill 安装指南](https://github.com/Tencent/BrowserSkill/blob/main/AGENT_INSTALL.md) · [用于 Windows x64 的已验证发行版](https://github.com/Tencent/BrowserSkill/releases/tag/cli-v0.5.0)
   Windows 新装的 BrowserSkill 文件默认写入当前用户的本地应用数据目录。已有同名目录联接时复用目标目录的上级位置。用户指定实际位置时传 `-SkillBase`，已有 CLI 在其他目录时传 `-CliPath`。
2. 检查 `bsk doctor`、`bsk status` 和 `bsk browsers`。`doctor` 成功不等于浏览器扩展已经连接。若提示扩展未安装或未连接，在当前对话给出正确商店链接，请用户在要使用的 Chrome/Edge 配置中确认安装或启用连接，回复「已连接」。已连接就验证实例。要求指定配置或有多个浏览器时，使用扩展提供的已核实实例 ID。局域本机未配对警告按官方指南处理，已有配对按原方式使用。[Chrome 扩展商店](https://chromewebstore.google.com/detail/browserskill/hhcmgoofomhgciiibhipgmgkgnoenaoi) · [Edge 扩展商店](https://microsoftedge.microsoft.com/addons/detail/browserskill/emacgiaaaiojkkpkddmmdfhmokgmnikg)
3. Windows 受限宿主先用原 `BSK_HOME` 和 `BSK_AUTO_START=0` 探查。仅在确认守护进程未运行时，按宿主提供的方式启动。命名管道提示 `os error 5` 时用宿主批准的单命令例外验证 IPC。保持原有守护进程、配对和确认设置。取得有效状态后，再在独立 Agent Window 打开小红书，明确选择已核验的浏览器实例。使用该 CLI 版本支持的 `open/sync/close`，或 `session start`、`navigate`、`cooperate sync` 和 `session stop`。后续交互以最新上下文与页面引用为准。[BrowserSkill 沙盒运行指南](https://github.com/Tencent/BrowserSkill/blob/main/docs/sandboxed-agents.md)
4. 用本校的真实关键词做一次站内查询并打开一篇相关图文，确认正文和照片能加载。记录查询和来源，关闭本次会话。能打开首页或 Chrome 已登录 Google，仍需以小红书搜索或笔记详情判断站点访问是否有效。

现有 CLI 或扩展因版本不兼容而受阻时，先用诊断和版本信息确认需更新的组件。已有 CLI 支持自更新时用 `bsk update --yes`，其余情况按官方安装指南更新对应组件。按已有方式重启守护进程，复核 `bsk status`、`bsk browsers` 和站内实际加载。更新期间可继续用已有公开资料取材。[BrowserSkill 安装指南](https://github.com/Tencent/BrowserSkill/blob/main/AGENT_INSTALL.md)

## 浏览器里的人工步骤

- 页面明确要求登录、扫码、验证码、账号选择或权限确认时，先在工作区记录学校、已完成的工作、搜索词、已验证的浏览器实例和现有素材路径。**先在当前对话通知用户，再等待浏览器交接。** 例如「请在刚打开的小红书网页完成扫码登录。完成后回到这条对话回复『已登录』，我会从『安徽大学 磬苑 文典阁』的搜索继续。」有可用会话且允许人工协助时，再以当前会话和新鲜页面引用启动 `bsk request-help`，让浏览器标出待完成位置。在等待期间继续可独立完成的取材工作。扩展未连接或浏览器协助不可用时，直接在对话给出浏览器里的操作位置和回复方式。
- 用户在浏览器中输入账号信息并完成身份验证。对话只接收「已登录」「已连接」等完成信号。交接记录只保留查询、任务阶段和必要的会话标识，避免保存密码、验证码、Cookie、令牌或配对链接。
- 用户回复或浏览器交接成功后，重新查会话是否存在。核对同一浏览器和账号所属站点状态，获取新页面观察和控制上下文，再执行剩余步骤。若会话已过期，用同一已授权浏览器重新打开小红书，沿用更新后的登录状态。以实际搜索和图文加载复验，继续同一学校的素材流程。
- 用户取消、交接超时或连接仍不可用时，关闭本次浏览器会话，并继续可访问的公开渠道。需要用户另做登录且当前账号无法访问时，在对话保留具体待办和原搜索词，收到回复后从该步骤续跑。
