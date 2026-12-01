# 声音布点与直接导出

先确定交付规格和音乐来源。按用户授权使用参考音轨。需要沿用参考混音且保持 AAC 音频包完全相同时，直接用 `finish.py` 封装参考 AAC。需要叠加真实环境声和拟音时，将获准使用的音乐作为连续底轨，起点保持原位置，再按画面安排独立声音。没有获准的参考音轨时，使用用户另选的音乐、原创配乐或包内生成的原创节拍。公开仓库只保留流程和模板。项目素材的网页、作者、授权和本地位置另存在任务目录。

## 按动作定声音

- 先看实际切点、遮挡峰值和入画方向，记录脚跟触地、风铃锤触发、雨滴落水、旗面盖住画面或纸页掠镜的帧。用真实录音或可用拟音试听筛选。若一个声音从开头到触点有 35 毫秒，布点应比对应画面动作早 35 毫秒。
- 环境声跟场所和距离变化。让雪地风、赛场远处人群、湖边雨、食堂人声各有自己的进出。室外进走廊时适当收窄高频和声场。可以用少量画外脚步给主观镜头提供在场感。生活声场中的人物谈话保持在远处，只有用户要求时才加入旁白。
- 接近风铃或纸张时留出可辨的短起音，延音回到环境。雨声既有连续雨幕也有少量可对准的近滴。对旗帜、柱子和翻页等可见过门，按物件与距离选音色。安静的切镜可只用环境声接续。
- 重新排镜后逐个更新音效锚点和环境声窗口，移除被删镜头的残留音效。短时压低音乐须围绕当前动作，原来的压低位置也要随之移动。整片试听切点前后、安静处及音乐最强处，复核响度、延音和重叠。

## 独立音源混音

用项目目录里的 `audio.json` 声明分镜时钟和音源。以下是结构示例，实际布点按渲染画面测定。`path` 相对 JSON 文件，`start_frame` 从零开始。

```json
{
  "video_frames": 1822,
  "fps": 60,
  "bgm": {"path": "audio/music.m4a", "source_start_seconds": 0, "gain_db": -2},
  "cues": [
    {
      "name": "走廊鞋底触地",
      "path": "audio/steps.wav",
      "start_frame": 413,
      "source_start_seconds": 0.12,
      "duration_frames": 10,
      "gain_db": -12,
      "fade_in_seconds": 0.005,
      "fade_out_seconds": 0.035
    },
    {"name": "翻页", "path": "audio/page.wav", "start_seconds": 24.3, "gain_db": -16}
  ],
  "ducks": [
    {"anchor_frame": 1460, "amount_db": -1, "attack_seconds": 0.09, "hold_seconds": 0.07, "release_seconds": 0.26}
  ]
}
```

`bgm` 可省略。其在成片始终从样本 0 起播，`source_start_seconds` 选择音源入点。底轨短于画面时末尾补静音。拟音在 `start_frame` 和 `start_seconds` 二选一，`duration_frames` 和 `duration_seconds` 可择一填写，不填就使用剩余素材至成片结尾。`gain_db`、淡入、淡出和音源入点可省略，默认均为 0。局部压低仅作用于底轨，`anchor_frame` 和 `anchor_seconds` 二选一，`amount_db` 为负值，至少填写一项正时长。可用字符串 `"30000/1001"` 表示分数帧率。时间端点对齐到最接近的 48 kHz 样本。

```text
python scripts/mix_cues.py --manifest PROJECT/audio.json --output PROJECT/mix.wav --report PROJECT/mix.qa.json
```

脚本交付 48 kHz、24 位立体声 WAV。报告记录每条的成片入点、出点、音源入点、实际样本数及 FFmpeg 测出的真峰值。超过 −1 dBTP 时降低相关音轨增益再渲染。播放听查声场、动作和音量，尤其核对有预留入声的拟音峰值是否对准画面动作。

## 先导出可播放成片

下面两种命令示例使用 30 fps 参考与 60 fps、1920×1080 画面。画幅和帧率按实际任务调整。先制作已核验的静音画面 MP4，再直接封装成片。需要剪映时，以通过验收后的画面和音频建立分轨草稿。

没有用户参考时，先运行 `python scripts/generate_reference.py --output PROJECT/inputs/demo-reference.mp4`。将同一个生成文件传给 `--reference`，也可作为混音清单的 `bgm.path`。路径相对清单位置填写，亦可先导出 AAC 再用作底轨。

```text
python scripts/finish.py --reference PROJECT/reference.mp4 --picture PROJECT/picture.mp4 --output PROJECT/film.mp4 --fps-multiplier 2 --size 1920x1080
python scripts/finish.py --reference PROJECT/reference.mp4 --picture PROJECT/picture.mp4 --mixed-audio PROJECT/mix.wav --output PROJECT/film.mp4 --fps-multiplier 2 --size 1920x1080
```

第一种沿用参考 AAC 的包和时间戳。第二种把已核验的 WAV 编入 AAC，成片保留原画面帧与音频时长；需要原参考 AAC 作为独立工程素材时加 `--extract-audio PROJECT/reference.m4a`。合成后复听已封装版本，确认开头音乐、画内触点和结尾与预览相符。字幕、拍摄资料、参考原片和原始音轨随各项目单独保存。
