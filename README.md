# Campus Anime Film · 校园动画短片

一个可安装到本机的 Codex 技能。输入大学名后，Codex 自查校区、校门题字、教学楼和真实校园活动，绘制并剪辑约 30 秒的手绘风校园短片，直接交付可播放的 MP4。需要回改时可同时保留剪映草稿。

v7.0 采用安徽大学磬苑 v14 和广州铁职院科教城的迭代经验。安大 v14 在 30.37 秒内安排 18 个段落，用可读的地标、连续的空间运镜、固定机位的天气变化和按帧对位的声音组成短片。实际画面取决于该学校的资料与可用的图像生成能力。[安徽大学 v14 案例](references/ahu-example.md) · [帧级分镜](references/ahu-v14-timing.json)

## 安装

**Windows PowerShell**

~~~powershell
$skillPath = Join-Path $env:USERPROFILE '.codex\skills\campus-anime-film'
git clone https://github.com/zhengtangbo/campus-anime-film.git $skillPath
~~~

**macOS 或 Linux**

~~~sh
git clone https://github.com/zhengtangbo/campus-anime-film.git ~/.codex/skills/campus-anime-film
~~~

也可以在 GitHub 选择 **Code → Download ZIP**。解压后把含 `SKILL.md` 的整个目录命名为 `campus-anime-film` 并放入 Codex 实际使用的个人技能目录。如果目录已经存在，先检查其内容和本地修改。启动新会话后可明确调用 `$campus-anime-film`。

## 使用

> 用 $campus-anime-film 做合肥工业大学

也可以只发送学校名。遇到资料齐全的多校区，技能会先核对主入口、地标和活动证据，选择一个校区贯穿全片。可以补充具体校区、想出现的地标、参考和时长。

- **默认成片**　1920×1080、60 fps、1822 帧，约 30.37 秒。
- **素材来源**　先用校方或可靠公开资料。真实校名、活动横幅和铭文逐个核验，校园生活可结合本校建筑合理演绎。关键广角缺机位时才启用浏览器补查。
- **镜头与节奏**　按校园全景、地标、盛会与生活细节分配时长。视角绕行用近、中、远景的视差，固定机位用云影、细雨、倒影和热气表现时间。磬苑 v14 用红旗掠镜露出文典阁，书页翻进热汤近景，片尾从刘文典像后撤并停在全景。[运镜与转场制作](references/camera-and-transition.md)
- **配乐与环境音**　可沿用用户确认的参考配乐。仅给学校名时可生成原创节拍和音轨。将远近人声、雨声、脚步、翻页和铃声按新剪点放入混音，再导出 MP4。[声音与成片交付](references/sound-and-delivery.md)
- **公开包**　包含可执行的工作流程、工具脚本和示例数据。每所学校的图片、参考片与原声另在对应项目中准备。

## 本地运行条件

建议使用有网页检索与图像生成能力的 Codex 环境。渲染用 Node.js LTS、Chrome 或 Edge、Python 3.10+ 与带 `libx264` 的 FFmpeg/FFprobe。生成剪映草稿时先确定本地剪映草稿目录。首次运行可以让 Codex 按文档检查和补齐依赖。[安装、浏览器与登录接续](references/setup-and-login.md) · [Remotion 渲染配方](runtime/README.md)

## 最小验证

在仓库根目录执行以下命令，生成带原创声音的 911 帧技术参考。可自行选择项目输出路径。

~~~sh
python scripts/generate_reference.py --output work/demo-reference.mp4
ffprobe -v error -show_entries stream=codec_name,avg_frame_rate,nb_frames -of json work/demo-reference.mp4
~~~

交付时用 `scripts/finish.py` 封装 MP4。沿用参考原声时逐包校验。加入环境音与拟音时，用 `scripts/mix_cues.py` 生成等长 WAV，传给 `finish.py --mixed-audio`。两条路径都核验音画和全片解码。镜头重复、标牌和预合成转场用 `scripts/audit_shots.py` 与 `scripts/audit_camera.py` 检查。

## 许可

项目的原创代码与文档采用 [MIT](LICENSE)。随附的剪映离线草稿组件保留其 Apache-2.0 与 MIT 上游许可。Remotion 由 npm 安装，使用遵循锁定版本的独立许可证。[第三方说明](scripts/vendor/README.md) · [Remotion 4.0.529 许可](https://github.com/remotion-dev/remotion/blob/v4.0.529/LICENSE.md)

