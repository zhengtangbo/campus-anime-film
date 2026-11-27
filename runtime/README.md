# Remotion 校园短片渲染

需要 Node.js、Chrome 或 Edge。当前项目使用 Remotion 4.0.529，依赖版本见 `package-lock.json`。首次运行从本目录执行 `npm ci --ignore-scripts --no-audit --no-fund`。

```powershell
node render.mjs --project "D:/项目/film.json" --assets "D:/项目/assets" --check
node render.mjs --project "D:/项目/film.json" --assets "D:/项目/assets" --out "D:/项目/preview" --frames 0,65,121 --scale 0.5
node render.mjs --project "D:/项目/film.json" --assets "D:/项目/assets" --out "D:/项目/picture.mp4" --concurrency 6
```

渲染输出为静音 H.264。成片按剪辑计划在后期编入音轨。对照固定参考时，先用 `ffprobe` 核对帧率和画面帧数，再按相同播放时长锁定分镜。30 fps 切换到 60 fps 时，将原切点及转场的位置和长度换算为双倍帧数，连续动作应渲染每个新帧。工具输出每个镜头的起止帧和转场帧数。起止帧均从零编号，`--range 70:99` 包含 70 和 99，`--shot S02` 包含该镜的入场转场。自定义浏览器可加 `--browser "C:/路径/chrome.exe"`。Chrome 需要在本机回环地址上为 Remotion 提供 DevTools 连接。输出路径与素材路径需分开，临时浏览器素材包会在输出路径的父目录创建、回收。

## 分镜配置

```json
{
  "width": 1280,
  "height": 720,
  "fps": 30,
  "totalFrames": 111,
  "shots": [
    {
      "id": "S01",
      "src": "01-aerial.jpg",
      "frames": 51,
      "motion": "pull"
    },
    {
      "id": "S02",
      "src": "02-winter-plate.jpg",
      "frames": 60,
      "motion": {"from": [1.03, 0, 0], "to": [1.09, -2, 0], "ease": "gentle"},
      "transition": {"type": "dissolve", "frames": 10},
      "environment": {"type": "snow", "amount": 13, "seed": "winter"}
    }
  ]
}
```

- 每镜 `id` 唯一，`src` 是相对素材目录的文件名，子目录用 `/`。使用视频时可写 `"media": "video"` 和 `sourceStart`（取材起点，单位为合成帧），并保证源视频够长。以镜头第一帧开始计时。
- `frames` 是该镜在成片占用的整数帧。每镜帧数之和必须等于 `totalFrames`。入场转场在当镜前若干帧完成，前一镜尾帧提供叠层。
- `motion` 支持 `push`、`pull`、`left`、`right`、`rise`、`down`、`hold`，也可以指定 `from`、`to` 和 `ease`。自定义数组依次是放大倍数、水平偏移百分比和垂直偏移百分比。偏移受当前放大倍数限制，以保证画面铺满。可用 `crop: [xPct, yPct]` 设定源图裁切焦点。
- `transition.type` 支持 `camera`、`cut`、`match`、`dissolve`、`sky`、`foreground`、`flash`。需要动作跨过剪辑点时使用 `camera`。`match` 由两镜的形状、视线和运动决定，渲染方式是直切。`sky` 在叠化中加入柔和高光。`foreground` 是带柔边的横向擦拭，`direction` 可取 `left` 或 `right`，`color` 可用六位十六进制设定光或遮挡色。
- 例如 `"transition": {"type":"camera","direction":"up","frames":18,"amount":14,"blend":"wipe"}` 写在后镜。`direction` 指虚拟相机的左、右、上、下、推、拉，依次为 `left`、`right`、`up`、`down`、`push`、`pull`。在剪辑点前 `frames` 帧加速，剪辑点后前 `frames` 帧让两镜沿同一速度运动并叠化或柔边揭开，再在后镜减速。`amount` 是全段偏移或缩放行程的百分比，默认 12。`blend` 默认 `dissolve`，`wipe` 可用 `softness` 调整边缘（3–30，默认 14）。若出镜的底片和图层都留有转场后的可读帧，可设 `postroll: true` 沿用这些内容帧。运行时为相机运动预留裁切边，核对首、中、尾的题字完整性。
- `actors` 接收顺序透明 PNG 或透明视频。PNG 使用 `frames` 和正整数 `stepFrames`，可用 `loop: false` 播完后保持最后一格。真正 60 fps 的序列使用 `stepFrames: 1`。视频写入 `video: {"src":"walk-alpha.webm","sourceStart":0,"frames":120,"loop":false}`，源起点与长度使用合成帧单位；循环素材省略 `loop` 或设 `true`。视频素材先验 alpha 通道和长度。
- 角色各帧使用同一画布和人物比例，步态应包含左右交替的支撑脚、摆动脚抬起与落地。`positionFrom/To` 是脚底锚点在画面的百分比，`heightFrom/To` 是人物画布占画面高度的百分比。画布内锚点默认 `[50,100]`，可用 `anchor` 统一指定，或用 `poseAnchors` 给 PNG 序列逐帧标记接触点。`space: "plate"` 让脚底与背景使用同一运镜，默认 `"screen"` 保留屏幕坐标。`delay` 是镜头内延迟，`opacity` 为可选整体透明度。比较相邻帧的支撑脚和地面纹理，确定两者在相机运动中保持接触。
- `layers` 接收按从后到前排序的透明图层，可为每层指定 `src`、`motion`、`opacity`。前景或远景的独立平面可用 `depth`（-1 至 1）随相机稍快或稍慢，透明图层建议与合成画幅一致。地标字层保持 `depth: 0`，与同一实体使用相同的镜内 `motion`。
- `environment` 可选 `light`、`petals`、`dust` 或 `snow`。用 `amount`（0–40）控制粒子密度或高光强度。`light` 可用 `x`、`y` 设定光源位置百分比。环境效果使用确定性随机数，同一帧可重复抽查。
- `weather` 可按镜头加入漂移的薄雾、轻微云影、地面反光或细颗粒。例如 `"weather":{"mist":{"x":55,"y":67,"width":78,"height":16,"opacity":0.12,"drift":3},"glint":{"x":44,"y":84,"width":28,"height":7,"opacity":0.12,"drift":2},"grain":0.035}`。`mist`、`cloud`、`glint` 各自选用，位置和宽高都以画幅百分比表示，`drift` 为每秒横向移动百分比，正值向右。控制雨后地面和云隙光的范围，独立校名图层位于效果之上。粒度由输出尺寸和目标编码决定，宜从低强度试起。
- `title` 可放置 `text`、`sub`、`from`、`frames`，位置可取 `center`、`lower-left`、`lower-center`。`style` 可用 `opening`、`closing` 或 `location`。画面中已从现场招牌读出校名时，可以省略标题。

有明确前景视差、镜内推进或场景物件掠镜时，参照[镜内运镜与画内转场](../references/camera-and-transition.md)制作分层素材或独立合成片段。已批准的成片做等长局部修订时，可先输出静音补片，再运行 `../scripts/splice_picture.py` 组接并保持原总帧数。
