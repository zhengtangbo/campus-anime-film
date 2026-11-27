# Campus Anime Film · 校园动画短片

一个可安装到本机的 Codex 技能。输入大学名后，Codex 自查校区、校门题字、教学楼和真实校园活动，绘制并剪辑约 30 秒的手绘风校园短片，交付 MP4 和本地剪映分镜草稿。

制作流程来自安徽大学磬苑和广州铁职院科教城样片。它按每所学校重新取材，参考磬苑版的景别、视差、光线接镜和节奏。可以得到同类效果，实际画面取决于该校的素材和可用的图像生成能力。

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
- **创意接镜**　选少量与画面有关系的动作。磬苑例片用狮头的亮点接看台弧线，书页掠镜接食堂，近柱遮住切点后露出塑像。[安徽大学案例](references/ahu-example.md) · [运镜与转场制作](references/camera-and-transition.md)
- **参考与原声**　用户可提供自己有权使用的参考视频。仅给学校名时，技能在当前项目中生成同规格的原创节拍和音轨。仓库收录节奏表与制作经验，不分发原参考影片、原声和学校照片。

## 本地运行条件

建议使用有网页检索与图像生成能力的 Codex 环境。渲染用 Node.js LTS、Chrome 或 Edge、Python 3.10+ 与带 `libx264` 的 FFmpeg/FFprobe。生成剪映草稿时先确定本地剪映草稿目录。首次运行可以让 Codex 按文档检查和补齐依赖。[安装、浏览器与登录接续](references/setup-and-login.md) · [Remotion 渲染配方](runtime/README.md)

## 最小验证

在仓库根目录执行以下命令，生成带原创声音的 911 帧技术参考。可自行选择项目输出路径。

~~~sh
python scripts/generate_reference.py --output work/demo-reference.mp4
ffprobe -v error -show_entries stream=codec_name,avg_frame_rate,nb_frames -of json work/demo-reference.mp4
~~~

实际成片与脚本生成的参考音轨可用 `scripts/finish.py` 逐包校验。镜头重复、标牌和预合成转场用 `scripts/audit_shots.py` 与 `scripts/audit_camera.py` 检查。

## 许可

项目的原创代码与文档采用 [MIT](LICENSE)。随附的剪映离线草稿组件保留其 Apache-2.0 与 MIT 上游许可。Remotion 由 npm 安装，使用遵循锁定版本的独立许可证。[第三方说明](scripts/vendor/README.md) · [Remotion 4.0.529 许可](https://github.com/remotion-dev/remotion/blob/v4.0.529/LICENSE.md)

