# 镜头一动，画面就闪？ · render-flicker-fix

暂停看教堂，台阶上沿很清楚。镜头往前推，那条亮边却一会儿有、一会儿没。整段视频没有黑帧，也可能出现这个问题。

这里有 **12 条可复制的中文提示词、一个 Codex Skill 和一份本地检查脚本**。只有视频也能定位可疑帧。要重新计算光照、修改模型和运镜，还需要对应的工程与渲染工具。

![第 314–359 帧整幅画面的边缘亮度残差，暖色为旧版，青色为新版](comparison.svg)

[看实测方法](#这座教堂是怎么改的) · [下载逐帧数据](measurements.csv) · [直接用提示词](#按症状选提示词)

**看过配套对比片的话，第 6–8 秒留意祭坛下方的石阶。** 左边是旧版，右边是新版。先正常播放，看那几条亮边连不连续。再暂停，看看长椅扶手上的木纹和圣像的发卷有没有一起被抹平。

## 先盯住一条石缝

镜头向前走，上一帧的石缝可能已经移到屏幕下方。直接把相邻两帧相减，连正常移动也会被算进去。试着把下面这段和原视频一起交给助手。

```text
找最闪的两秒，盯住同一条石缝。把前后两帧的石缝对齐到中间帧，
剔除刚露出来的区域和对不准的位置。分别看石缝、石板平面和上面的反光。
如果只有反光连续滑过，保留它。若同一处石板在相邻几帧忽明忽暗，
给我对应帧号和局部对照，查它最早出现在哪一步。
能开工程就保留原版，先做一次只改一项的短测，别一上来就重渲全片。
```

## 按症状选提示词

| 看到什么 | 可以直接试的两条 |
| --- | --- |
| 一张图看着好好的，播放才闪 | [01 固定机位](skills/render-flicker-fix/references/locate.md#prompt-01) · [02 对齐同一块表面](skills/render-flicker-fix/references/locate.md#prompt-02) |
| 导出后才有问题，或地面亮斑在跑 | [03 原帧对照成片](skills/render-flicker-fix/references/locate.md#prompt-03) · [04 区分反光和闪烁](skills/render-flicker-fix/references/locate.md#prompt-04) |
| 金边忽隐忽现，贴花穿进底板 | [05 细线覆盖](skills/render-flicker-fix/references/render.md#prompt-05) · [06 共面冲突](skills/render-flicker-fix/references/render.md#prompt-06) |
| 暗部斑块乱跳，木纹冒白点 | [07 采样与降噪](skills/render-flicker-fix/references/render.md#prompt-07) · [08 材质高光](skills/render-flicker-fix/references/render.md#prompt-08) |
| 抬头时柱子一格格挪，静止的墙也在变亮 | [09 运镜与快门](skills/render-flicker-fix/references/motion.md#prompt-09) · [10 静态照明](skills/render-flicker-fix/references/motion.md#prompt-10) |
| 画面稳定了，但花纹也糊了 | [11 排查拖影](skills/render-flicker-fix/references/motion.md#prompt-11) · [12 前后对照](skills/render-flicker-fix/references/motion.md#prompt-12) |

## 装到 Codex

把这段发给 Codex。只复制提示词可以跳过安装。

```text
请用 $skill-installer 安装这个仓库里的 render-flicker-fix
https://github.com/starwakelabs-sketch/render-flicker-fix/tree/main/skills/render-flicker-fix
```

装好后，新开一轮对话并附上视频或工程。

```text
用 $render-flicker-fix 检查这段动画。帮我找两处最值得回看的位置，
写清物件、帧号、排除了什么和怎么复测。先保留原片。
```

[查看 Skill](skills/render-flicker-fix/SKILL.md) · [下载仓库](https://github.com/starwakelabs-sketch/render-flicker-fix/archive/refs/heads/main.zip)

## 在本机找可疑帧

[检查脚本](skills/render-flicker-fix/scripts/check_flicker.py) 用 CPU 分析亮度，不会写回视频或上传文件。使用 Python 3.10+，在独立环境里安装 NumPy 和支持 DIS 光流的 OpenCV。以下命令在仓库根目录执行，换成自己的文件名，输出目录需要是新目录。

```sh
python3 -m pip install numpy opencv-python-headless
python3 skills/render-flicker-fix/scripts/check_flicker.py clip.mp4 --out report
```

先看 `report/summary.json` 的 `auto_cuts`。检测到明显硬切时会中断匹配。快速甩镜、闪白可能误判，叠化也可能漏检。知道切点时，可以像下面的例子一样手动指定。

## 这座教堂是怎么改的

旧片的 960 帧都在。逐帧生成的颗粒会改变平整石材的亮度，远处的细金线随着机位移动也会时隐时现。新版保留了穹顶壁画，重做了木椅的端板和磨损、石像五官与衣褶的表面细节。防闪主要动了三处。

1. **让光影跟住物体。** 用 Blender Cycles 在 80 个视点预先计算光照和深度，各镜头的采样上限为 36–56。Ashen Metal 按三维表面重新投影，结合深度和遮挡选择可用的视图，相邻帧共享这些结果。去掉逐帧变化的随机颗粒。
2. **让细边有足够的采样。** 先在 2560 × 1440 下进行 4× MSAA，再输出 1920 × 1080。每帧在快门范围内取 5–11 个时刻，按实际相机位姿重新绘制，合并成一次曝光。
3. **把运镜和正常的光线变化分开看。** 调整了地面推进和抬头两段的速度。烛火与彩窗反光仍然保留。对比片 6–8 秒来自两版原片的 13–15 秒，这段机位与时间一致。

下面的参数只适用于《穹顶之上》的两条 **40 秒、24 fps 原片**。示例以 `v2.mp4` 和 `v3.mp4` 为文件名，排除烛火特写和片尾渐暗。仓库中的 20 秒分屏经过重新剪辑，检测时请勿套用这些帧号。这个仓库提供排查工具和实测数据，影片与教堂工程未打包进 Skill。

```sh
for version in v2 v3; do
  python3 skills/render-flicker-fix/scripts/check_flicker.py "$version.mp4" --out "$version-report" \
    --no-auto-cuts --cuts 121 241 313 361 409 481 673 841 --skip 361-408 950-960
done
```

两版均缩到 640 × 360，各有 885 个可用中心帧。可在 [逐帧数据](measurements.csv) 按 `version` 分组复算，石阶镜头对应 `segment = 4`。

| 运动对齐后，每个有效帧的平均值 | 旧版 | 新版 |
| --- | ---: | ---: |
| 平坦区亮度残差 | 0.4399 | 0.2926 |
| 边缘亮度残差 | 1.6463 | 1.2060 |
| 有效像素覆盖率 | 68.95% | 69.88% |
| 石阶所在整段的边缘亮度残差 | 2.1933 | 1.6389 |
| 石阶所在整段的有效像素覆盖率 | 74.49% | 65.77% |

前两项分别下降约 33% 和 27%。这里只衡量运动对齐后剩下的亮度波动，不能直接换算成肉眼感受到的闪烁程度。两版同时改变了光照、材质和部分运镜，无法单独归因。新版开门处第 29 帧仍有局部峰值，门缝显露的区域尤其容易影响光流匹配。

## 怎么读报告

- 帧号从 1 开始，排除区间包含两端。每段至少三帧，首尾帧只用作参照。按实际解码顺序分析，变帧率素材请查原时间戳。默认缩到 640 像素宽，不放大小片。细线看不见时可以加 `--width 1280`。
- `strongest` 给出平坦区局部波动最大的几个候选帧和原图坐标。坐标从左上角的零点起算。存在正峰值时，`peak.png` 从左到右依次是对齐的前一帧、中间帧和对齐的后一帧。框外可能存在对齐失败的位置。
- `frames.csv` 的 `flat_mae` 与 `edge_mae` 分别统计平坦区和边缘的波动。先对齐前后帧，计算中间帧与两侧平均值的差，再取绝对值求平均。`patch_peak` 是 19 × 19 窗口内先平均再取绝对值的局部峰值。数值单位为 8 位灰阶。
- 双向匹配回不到原处、过暗、过亮和局部反差过大的像素会被排除。强反光和遮挡仍可能误判。检查 `coverage`、`flat_fraction` 和 `edge_fraction`，样本不足会留空。若某类像素很少，不要据此得出整片稳定的结论。

比较两版时，用相同检测宽度、切点、帧率和排除区间，回到原片复看同一物件。改了运镜、材质和曝光，就按整体改版说明。数字下降也可能因为纹理被抹掉、镜头变慢或可用像素变少。
