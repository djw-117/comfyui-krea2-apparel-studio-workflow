# JOANNA × Krea 2 服装棚拍工作流

> 把单件服装的店内挂拍 / 平铺原图，稳定转成图二式「奶油暖调幽灵模特棚拍」展示图：去掉衣架、吊牌、货架和杂衣，保留领型、纽扣、贴袋、袖型与针织纹理。

![原图与影棚成片对比](docs/对比_原图与影棚成片.jpg)

## 1. 先看结论：已经帮你做到哪一步

- 使用的是指定的本地 **`krea2_turbo_fp8_scaled.safetensors`**
- 用 **Krea 2 General Edit V2 LoRA** 做「通用编辑」；用 `comfyui-krea2edit` 的 **source patch + grounded encode** 两段保真链路锁住衣服结构。不是普通图生图，也不是直接换背景。
- 已在本机用你给的原图实际跑通：**原图 960×1280 归一化输入 → 模型 1024×1368 → 成片 1200×1600、内嵌 sRGB ICC 的 JPG，约 370 KB**。成片无衣架、无吊牌、无文字水印；四粒纽扣、青果领、双贴袋、罗纹袖口和下摆均保留。
- 已实测批量脚本：默认开衫预设单张 152.8 秒（RTX 3060 12GB，模型已热），首次冷启约 290 秒；通用预设连续两张分别 140.5 / 138.5 秒，无需每次重载工作流。通用预设对同一开衫也能干净出图。
- 交付 **ComfyUI 单张交互工作流 JSON、批量目录版工作流 JSON、API 模板、批量转换器、预设、示例输入与样片、本说明**。

## 2. 30 秒上手

### 方式 A｜在 ComfyUI 里调一张（推荐先做）

1. 启动 ComfyUI。如果启动时报日志编码错误，用本目录的 `start_comfyui_utf8.bat`（仅在一个 ComfyUI 都没开时用）。
2. 打开 `http://127.0.0.1:8188`，把 `workflows/01_单张棚拍_Krea2.json` 拖进 ComfyUI 画布。
3. 左侧 Load Image 已预置示例 `joanna_example_cardigan.jpg`；也可点上传换你的服装图，保持是单件挂拍/平铺原图。
4. 其余参数不用动，点 **运行 / Queue**。第一次等约 3–5 分钟；之后热模型约 2.5–3 分钟。
5. 成片位于 `ComfyUI/output/JOANNA_studio/clothing_studio_*.png`。满意后按方式 B 批量。

### 方式 B｜直接批量（本次交付主推）

1. 把服装原图（`.jpg/.jpeg/.png/.webp/.bmp/.tif`）放进 `input_clothes/`。
2. 确认本地 ComfyUI 已在 `127.0.0.1:8188` 运行（已启动的话不用重启）。
3. 双击 **`run_batch.bat`**。也可以命令行运行：

```powershell
& 'E:\ComfyUI-aki\ComfyUI-aki-v3\python\python.exe' 'D:\work dsh\H3 voide\joanna_krea2_studio_kit\batch_convert.py' --dry-run
```

`--dry-run` 只显示清单，不生成；确认后去掉它再运行（等同双击 `run_batch.bat`）。已有成片会自动跳过，新增的图继续做；需要重做加 `--force`。

4. 成片输出到 `output_clothes/`：`原文件名_棚拍.jpg`，**1200×1600 / 3:4 / JPG quality 95 / 4:4:4 色度 / 渐进式**；`batch_manifest.json` 记录 seed、prompt_id、耗时、尺寸、错误，可审计可续跑。

### 方式 C｜直接拖批量目录版工作流

`workflows/02_批量目录棚拍_Krea2.json` 是 ComfyUI 画布内批量版：用已安装的 WAS Load Image Batch（`all_images` 列表）读入整个文件夹，一次「运行」逐张独立推理，WAS Image Save 按原文件名保存 JPG。  
WAS 节点出于安全只允许读取 ComfyUI 的 `input/output/temp` 根目录，因此本版读取 **`E:\ComfyUI-aki\ComfyUI-aki-v3\ComfyUI\input\joanna_studio_input`**，`folder` 已填为 `joanna_studio_input [input]`，该文件夹已建好并放入示例图；请将需要批量的原图也复制到这里（不是工作流包的 `input_clothes`）。输出在 `ComfyUI/output/JOANNA_studio/批量棚拍_原文件名.jpg`。此版直接出 1024×1368 JPG；需要 1200×1600、断点续跑、失败重试、manifest，用方式 B。

## 3. 为什么不是「普通图生图」

```text
服装原图 ─┬─► 像素保真参考 source_image ──► VAE Encode ─┐
          └─► Qwen3-VL 看图理解+编辑指令 ─► Grounded Encode ┤
                                                              ▼
主模型 Krea 2 Turbo ─► General Edit V2 LoRA ─► Krea2 Edit Model Patch（保真核心）
                                                              ▼
                                                  KSampler 8步 / CFG 1
                                                              ▼
                                                VAE Decode ─► 奶油棚拍成片
```

- **主干**只走一次编辑：原图人物/衣服身份由 source tokens 带过来，不是先重画一件再换背景。
- **General Edit V2** 擅长移除杂物、换背景、重打光；`ref_boost=4.0` 把生成内容往参考图拉，既保持版型，也能彻底去掉衣架、挂钩、吊牌。
- **Grounded Encode** 让 Qwen3-VL 同时看到原图和指令，知道「只留这一件、不要木衣架、不要金属钩、不要吊牌」。
- **Krea2EditModelPatch** 是必须的自定义节点；只装 LoRA、用普通 KSampler 接法是出不来这个效果的。
- 输入按 Krea 2 的最佳区间压到约 1MP（最长边 1280），最后由 Pillow LANCZOS 输出 1200×1600；不是把 1024 拉伸成低质大图。

## 4. 本机环境与已安装依赖

模型根目录：`E:\ComfyUI-aki\ComfyUI-aki-v3\ComfyUI\models`

| 角色 | 实际使用的文件 | 状态 |
|---|---|---|
| 主模型 UNETLoader | `diffusion_models\krea2_turbo_fp8_scaled.safetensors` | 原有，已接入 |
| 视觉/文本编码器 CLIPLoader `type=krea2` | `text_encoders\qwen3vl_4b_fp8_scaled.safetensors` | 原有，已接入 |
| VAE | `vae\qwen_image_vae.safetensors` | 原有，已接入 |
| 编辑 LoRA | `loras\Krea2\krea2_general_edit_v2_r128.safetensors` | 本次已下载；SHA-256 `fbca6ab74b9bef3db8de1d4a49b93d4fe7a778f5d4ae6995e0769ea8de736f00`，与官方 LFS 哈希一致 |
| Krea2 编辑节点 | `custom_nodes\comfyui-krea2edit` **v2.0.0** | 本次已升级；旧版备份在 `D:\work dsh\H3 voide\joanna_listing\work\comfyui-krea2edit_v1_backup` |
| 批量 GUI 节点 | `custom_nodes\was-node-suite-comfyui`（Load Image Batch / Image Save） | 原有，已接入 |
| 示例输入 | `input\joanna_example_cardigan.jpg` | 已复制到 ComfyUI input，单张 JSON 打开即可看到 |

> **启动环境的重要坑**：这套 ComfyUI 在本机直接用默认 GBK 控制台启动时，`ComfyUI-Danbooru-Gallery` 会因 emoji 打印 `UnicodeEncodeError` 导致启动退出。必须先设 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`。本套 `start_comfyui_utf8.bat` 与 `run_batch.bat` 已写入该设置。  
> 如果你已有自己稳定的 ComfyUI 启动器且能正常启动，就继续用你的；只要保证 8188 端口可访问即可，也可用 `--server http://127.0.0.1:8188` 改端口。

## 5. 文件清单

```text
joanna_krea2_studio_kit/
├─ README.md                          本说明
├─ batch_convert.py                   ★ 批量主程序（ComfyUI API，逐张提交/导出/续跑）
├─ presets.json                       ★ 提示词与参数预设（开衫专用 / 通用单件服装）
├─ run_batch.bat                      ★ 双击批量（默认读 input_clothes → output_clothes）
├─ start_comfyui_utf8.bat             本机 UTF-8 启动 ComfyUI 的便捷脚本
├─ workflows/
│  ├─ 01_单张棚拍_Krea2.json          ★ ComfyUI 画布加载：单张交互、带中文分组注释
│  ├─ 02_批量目录棚拍_Krea2.json      ★ ComfyUI 画布加载：WAS 列表批量
│  └─ api_workflow.json               批量程序读取的 API 模板（也可被 API 客户端使用）
├─ input_clothes/                     放入你的服装原图（已带一张示例）
├─ output_clothes/                    成片与 batch_manifest.json（已带一张实测样片）
└─ docs/
   ├─ 对比_原图与影棚成片.jpg         原图→成片对比预览（2160×1680）
   └─ 验证记录.md                     实际运行结果与检查项
```

## 6. 批量程序常用姿势

以下都把 `batch_convert.py` 所在路径换成本目录；用 ComfyUI 自带 Python（有 `requests`、`Pillow`）。

| 需求 | 命令追加参数 |
|---|---|
| 先看哪些会跑、seed 是什么 | `--dry-run`（不会上传/生成） |
| 换通用预设（不锁定奶白色） | `--preset garment_warm_general --item "black knit cardigan"`；`--item` 可省略，默认 `garment` |
| 只做前 2 张试拍 | `--limit 2 --output "D:\...\试拍输出"` |
| 同样 seed 对比不同提示词 | `--seed 20261222 --same-seed` |
| 想要 PNG / 同时保留模型原始 PNG | `--export png` 或 `--export both --keep-raw` |
| 成片想保持 1024×1368，不放大 | `--export-size native` |
| 成片想等比重导出更大尺寸 | `--export-size 1500x2000`（保持 3:4；脚本等比铺满后居中裁切微小余量，不拉伸）。若要其它比例，请先试 1 张并确认不会裁到袖子/下摆 |
| 之前失败/想重新抽卡 | 加 `--force`；或删对应输出文件后重跑 |
| 递归读取子文件夹 | `--recursive` |
| 改端口/远程主机 | `--server http://127.0.0.1:8188` |
| 控制单张等待/重试 | `--timeout 1200 --retries 1`（默认；每轮约 2.5–5 分钟） |

**默认批量策略：**按文件名排序，第 `i` 张使用 `预设 seed + i`（首张 `20261222`，第二张 `20261223`…）；输出文件名保持原 stem。若两个子目录有同名文件且开启了 `--recursive`，后完成者会看到 `.jpg` 已存在而跳过，建议避免重名或分批输出。**已完成跳过**判断以主输出 `.jpg` 或 `.png` 是否存在且非空为准；manifest 仍保留首次成功记录。单张失败会按 `--retries` 重试，仍失败则写入 `last_error` 并继续后面的图，最终退出码 1。

### 示例：通用混色批量

```powershell
$kit = 'D:\work dsh\H3 voide\joanna_krea2_studio_kit'
& 'E:\ComfyUI-aki\ComfyUI-aki-v3\python\python.exe' "$kit\batch_convert.py" `
  --input 'D:\服装原图' --output "$kit\output_general" `
  --preset garment_warm_general --item 'women's cardigan' --limit 5
```

> 通用预设不写死奶白色和具体扣子数量，强调 `original color / pattern / closures / preserve every design detail`，适合颜色、款式不同的单件服装。它是通用安全起点，不等于对任何品类 100% 保真；首批请人工抽检。默认的 `knit_cardigan_ivory` 为本次奶白开衫专用提示词，别拿它去跑大面积深色/复杂印花衣服。

## 7. 预设与关键参数（已实测起点）

| 节点 / 参数 | 值 | 说明 |
|---|---|---|
| UNETLoader | `krea2_turbo_fp8_scaled.safetensors` / `default` | 按你指定底模；12GB 显存下走 ComfyUI 动态显存加载 |
| CLIPLoader | `qwen3vl_4b_fp8_scaled.safetensors`，`type=krea2`，`device=default` | 必须带视觉塔；用于 grounded encode |
| LoRA | `Krea2\krea2_general_edit_v2_r128.safetensors`，强度 `1.0` | 只加载这一个 LoRA；不要把 identity_edit 和 general_edit 同时拉到 1.0 |
| Krea2EditModelPatch `ref_boost` | **4.0** | 参考保真旋钮；4 是 General Edit V2 推荐起点。太高（近 10+）不容易删杂物，太低容易换款 |
| `ref_boost_a` / `fit_mode` / position | `1.0` / `fit` / `aligned (trained)` | 单参考图时 `ref_boost_a`、`ref_position_a` 不起主要作用；`fit` 是 V2 训练匹配几何，不要改 `crop (legacy)` |
| Grounded Encode `grounding_px` | 768 | 看图的语义分辨率；想更强指令遵循可试 512，但可能丢细节 |
| 正向 / 负向 | 开衫棚拍提示词 / 空 | CFG=1 时负向基本无效，但节点保留兼容；若用 Raw 底模 CFG>1 才需认真写负向 |
| KSampler | `steps=8`、`cfg=1.0`、`euler`、`simple`、`denoise=1.0` | Krea2 Turbo 快速路径；无需 20–40 步。固定 seed，同款同图可复现 |
| EmptySD3LatentImage | `1024×1368×1` | 3:4 竖版；12GB 显存的稳妥起点。想更高分辨率建议先在脚本后处理放大；模型内超过 ~1.5MP 未在本机验证 |
| 输出后处理 | Lanczos 等比铺满 → `1200×1600`，JPG q95，subsampling=0，内嵌 sRGB ICC | 只由 `batch_convert.py` 做；GUI JSON 直接保存 1024×1368 PNG / JPG |
| 输入预处理 | EXIF 转正、RGB、最长边≤1280、等比缩小 | 保留高分辨率原图不被撑爆显存；不拉伸变形 |

### 提示词怎么写才像「图二」

`presets.json` 的开衫提示词按 5 段写，可复用这个框架：

1. **任务与输出形态**：`premium e-commerce ghost-mannequin product photograph of the exact same … cardigan`；`ONLY the single cardigan, upright and perfectly centered, as if worn by an invisible mannequin`。
2. **具体保真清单**：`wide ribbed shawl collar`、`ribbed front placket with four brown marbled oval buttons`、`both front patch pockets with ribbed curved top edges`、`long relaxed sleeves, ribbed cuffs and ribbed hem`、`soft fuzzy brushed knit surface`、`exact silhouette, proportions, color and texture`。
3. **明确删除清单**：`Completely remove the wooden hanger, metal hook, hanging string, paper tags, other clothing, rack, clips, people, hands and shop background - none of them should remain.` 对衣架/挂钩/纸吊牌要逐项点名，比单说「去背景」有效。
4. **场景与光**：`seamless warm ivory-beige studio backdrop with a subtle creamy gradient`、`soft diffused golden-hour studio lighting from the upper left`、`gentle natural shadows in the folds`、`luminous creamy off-white fabric with corrected warm color cast`。
5. **镜头与质量收尾**：`quiet-luxury fashion catalog photography, photorealistic, tack sharp knit texture and buttons, 85mm lens, clean composition with even breathing room around the entire garment, no text, no watermark, no props`。

**改款时改什么：** 把颜色、品类、领型、扣子数、贴袋/拉链/抽绳等换成目标衣服能确认的特征；不要把别的衣服的细节带过去。通用预设用 `{item}` 注入 `--item` 的英文描述。**不要写**「羊绒、羊毛、真丝、100%…」等吊牌/洗水唛没确认的材质，也不要写「显瘦、不扎、不起球、保暖」等未经证实的功效；棚拍图只能用肉眼可见的版型/纹理词。

## 8. 验收与平台发布注意

- **先看结构**：领口形状、扣子数量与颜色、门襟、口袋数量/位置、袖口与下摆罗纹、整体比例；把这四项和原图对照一遍。
- **再看颜色**：原图在暖黄店内光下偏黄；成片做中性化后是奶白/奶油暖调。不同显示器有差异，色差敏感款建议同时保留未经调色原图，并在详情注明「因拍摄光线/显示设备不同，颜色以实物为准」。
- **检查杂物残留**：四角是否还有衣架、挂钩、吊牌、别针、领标、杂衣、手部或背景反光。开衫默认预设已实际检查无这些残留。
- **平台用法**：本成片 1200×1600（3:4）带干净暖背景、无文字牛皮癣、无水印，适合抖音商品卡/橱窗展示、详情首屏、淘宝详情页竖图；淘宝/天猫搜索主图若严格要求 1:1，请按平台当期规范另出方图并重新检查留白，不要硬裁掉袖口。
- **生成式边界**：Krea2 会重新绘制细节——针织绒毛、纹理走向、纽扣反光可能与实物有轻微差异，这是生成式棚拍的共同局限。成片用于视觉展示，不应当作面料成分/安全类别/功效的证明；吊牌信息请以原始吊牌和洗水唛为准。批量上线前请做一张一验的抽检。
- **授权提醒**：`krea2-identity-edit` 仓库的 `krea2_general_edit_v2*` LoRA 卡写明：个人/非商业免费，商业使用需向作者单独取得授权；Krea 2 底模亦有其社区许可。用于店铺商用发布前，请向模型权利方确认并取得相应许可；如暂不能取得，可先用本工作流打样，最终商用图改用授权明确的模型或实拍。此说明不构成法律意见。

## 9. 常见问题（本机真实踩坑）

| 现象 | 原因 / 处理 |
|---|---|
| `无法连接 ComfyUI：http://127.0.0.1:8188` | 先启动 ComfyUI；双击 `start_comfyui_utf8.bat`，等 1–2 分钟到 `http://127.0.0.1:8188` 能打开。不要同时开两个实例抢 8188 |
| 启动报 `UnicodeEncodeError: 'gbk' codec can't encode …` | 设 `PYTHONUTF8=1` 和 `PYTHONIOENCODING=utf-8`，或用 `start_comfyui_utf8.bat` / `run_batch.bat` |
| 打开工作流出现红色缺节点 `Krea2EditModelPatch` / `Krea2EditGroundedEncode` | `comfyui-krea2edit` 不是 v2，或没重启；核对 `custom_nodes\comfyui-krea2edit\__init__.py` 出现 `nodes v2.0.0 loaded`，重启 |
| 预检提示找不到 LoRA | 确认文件精确在 `models\loras\Krea2\krea2_general_edit_v2_r128.safetensors`（Windows 列表可能显示反斜杠），重启 ComfyUI 让它扫描；不要只改预设名字不改文件 |
| 第一次很慢、进度条长时间不动 | 正常。12GB 显存会把 12GB 模型动态装卸，冷启含约 70 秒初始化；实测首个任务约 290 秒，热后约 150–170 秒/张。期间看 `nvidia-smi` 是否有显存/GPU占用、日志是否仍推进 |
| 提示显存不足 | 关掉其它吃显存程序；或把 EmptySD3LatentImage 设成 `896×1200` / `768×1024`（参数空间内，未在本机逐档实测）；批量时不要并行提交两个相同大任务（本脚本设计为串行） |
| 通用预设颜色变了 / 没有做成 ghost 效果 | 先在 `--limit 1` 抽检；把 `--item` 写得更具体（颜色、品类、关键结构）；不要用专用开衫预设硬跑深色或完全不同品类。必要时复制预设单独调词，保留保真清单与删杂物清单 |
| 想只调一张、不批量 | 用 `01_单张棚拍_Krea2.json`；改 seed、steps 或指令后点运行即可，不必动 batch 程序 |
| 画布中批量版与脚本结果尺寸不同 | 画布批量版直接保存模型 1024×1368 JPG；脚本额外统一做 1200×1600 Lanczos 与 q95。专业上架建议以脚本成片为准 |

## 10. 本次实测记录

详见 [`docs/验证记录.md`](docs/验证记录.md)。摘录：

- 默认开衫预设，经 `batch_convert.py` 全流程：`预检通过 → 上传 960×1280 → 提交 prompt 18dc0763… → 完成 152.8s → 示例_奶白青果领针织开衫_棚拍.jpg 1200×1600，372026 字节，内嵌 sRGB ICC`。
- 二次运行命中已有成片自动跳过，不重复占 GPU。
- 批量多图与通用预设的结果、批量画布列表版的测试结果、工作流拓扑校验详见验证记录。

## 11. 模型来源与致谢

- Krea 2 / Krea 2 Raw / Turbo：Krea AI（本地已有权重，按其许可证使用）。
- Krea 2 Identity / General Edit V2 LoRA 与节点：[conradlocke/krea2-identity-edit](https://huggingface.co/conradlocke/krea2-identity-edit) · [lbouaraba/comfyui-krea2edit](https://github.com/lbouaraba/comfyui-krea2edit)。本工作流只用 **General Edit V2** LoRA；节点已升级到 v2.0.0 以支持 `ref_position` 等 V2 输入。
- 批量目录版使用本机已有 [WAS Node Suite](https://github.com/WASasquatch/was-node-suite-comfyui) 的 `Load Image Batch`（all_images 列表输出）和 `Image Save`；批量主推 `batch_convert.py` 只依赖 ComfyUI 原生 API，不依赖 WAS 也能跑。
