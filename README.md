# Qwen-Image-2.1 本地部署套件（ComfyUI）

在 Apple Silicon（M4 Pro / 24GB 实测）上跑通 **Qwen-Image-2.1** 的完整方案：
低内存部署配方 + 一个「提示词优化」自定义节点 + 两个开箱即用的工作流。

> 实测数据（M4 Pro 24GB）：出图峰值内存约 13GB、跑完自动回落到 0.5GB；
> 1024px 单张 8 步加速约 2 分钟；空闲时整机 free 80%+。

---

## 亮点

- **🧠 提示词优化节点（LLM 导演）**：把你的大白话 + 参考图发给任意 OpenAI 兼容模型
  （默认指向本机跑着的破甲版 Qwen3-VL-8B），按结构化规则产出**分层提示词**：
  主体与锚点 / 动作与姿态 / 环境与背景 / 光线与氛围 / 材质与细节 / 风格与画质；
  输出上限（字数 + token）、温度、思考开关全部可配，API/URL/模型名都能改成云端。
- **💾 低内存配方**：GGUF Q4 的 unet（4.20GB，比官方 int8 省 2.7GB）
  + `--cache-none` + `--disable-smart-memory`（跑完自动卸载模型）
  + 提示词模型「空闲 60 秒自动休眠」（睡着只占几十 MB）。
- **🖼 两个工作流**：纯文生图 / 图+文生图（参考图编辑，最多 16 张参考图；
  **复制图片 → 点选图片节点 → Ctrl+V 直接粘贴**）。
- **📝 踩坑记录全公开**（见文末「已踩过的坑」）——省你几个晚上的时间。

## 目录结构

```
nodes/qwen_prompt_optimizer.py      # 自定义节点：提示词优化（LLM 导演）
workflows/qwen21_文生图.json          # 工作流①：纯文生图（含提示词优化）
workflows/qwen21_图+文生图.json       # 工作流②：参考图 + 文字 → 出图/编辑
scripts/serve-8b.sh                 # 8B 优化模型本地服务（llama.cpp，含空闲休眠）
scripts/com.local.qwen-image-8b.plist  # 对应 launchd 自启模板
scripts/launch-comfyui.sh           # 一键启动（先拉优化服务，再拉 ComfyUI，再开浏览器）
scripts/lowmem.sh                   # 内存开关（出图前停掉其它 LLM 服务）
scripts/parallel_dl.py              # 多线程分段下载（hf-mirror 单连接会被限速）
```

## 快速开始

### 1. ComfyUI 本体

```bash
git clone https://github.com/comfyanonymous/ComfyUI.git ~/ComfyUI
cd ~/ComfyUI && uv venv venv --python 3.11
uv pip install --python venv/bin/python torch torchvision torchaudio
uv pip install --python venv/bin/python -r requirements.txt
```

> 国内镜像装依赖时，`comfyui-workflow-templates` / `comfyui-frontend-package`
> 这两个纯 UI 包的 pin 可能滞后，放宽 pin 即可。

### 2. 两个自定义节点

```bash
cd ~/ComfyUI/custom_nodes
git clone https://github.com/city96/ComfyUI-GGUF
git clone https://github.com/pottokao-dotcom/ComfyUI-GGUF-Qwen3VL-TE   # 关键补丁
cp <本仓库>/nodes/qwen_prompt_optimizer.py .
```

`ComfyUI-GGUF-Qwen3VL-TE` 负责两件事：让 `UnetLoaderGGUF` 认识 Qwen-Image-2.1 的
DiT 架构；修 Qwen3-VL GGUF 文本编码器的 12288 维报错。

### 3. 下载模型（全部可从 hf-mirror.com 拉，建议用 `scripts/parallel_dl.py`）

| 文件 | 体积 | 来源 | 放到 |
|---|---|---|---|
| `qwen-image-2.1-Q4_K_M.gguf` | 4.20 GB | `unsloth/Qwen-Image-2.1-GGUF` | `models/unet/` |
| `qwen3vl_8b_w4a8_heretic.safetensors`（去审查版编码器） | 6.31 GB | `pottokao/Qwen-Image-2.1-Text-Encoder-Heretic-W4A8` | `models/text_encoders/` |
| （正式版编码器，二选一）`qwen3vl_8b_w4a8.safetensors` | 6.31 GB | `Comfy-Org/Qwen-Image-2.1` | `models/text_encoders/` |
| `qwen_image_2.1_vae_comfy.safetensors` | 0.64 GB | `Comfy-Org/Qwen-Image-2.1`（vae/qwen_image_2.1_vae_bf16） | `models/vae/` |
| `qwen_image21_turbo_8step_lora.safetensors`（8 步加速 LoRA） | 0.61 GB | `Zabin/Qwen_Image_2.1_Turbo_8Steps` | `models/loras/` |
| 优化模型 `…Q4_K_M.gguf` + `…mmproj-Q8_0.gguf` | 5.03 + 0.72 GB | `mradermacher/Huihui-Qwen3-VL-8B-Instruct-abliterated-GGUF` | `~/Models/q3vl-8b-abl/` |

> 加速 LoRA 备选：`xingewh/Qwen-Image-2.1-viggle-turbo-v0.2-5step-lora-r256_comfy`
> 里的 **v0.2.1 r128（0.65GB）**——Viggle 官方蒸馏，明确支持参考图编辑。

### 4. 起服务

```bash
echo "你的本地API密钥" > ~/.llm-api-key      # 一行即可，llama-server 用它做 Bearer 校验
sed -i '' "s|REPLACE_WITH_YOUR_PATH|$HOME/Models|g" scripts/com.local.qwen-image-8b.plist
cp scripts/com.local.qwen-image-8b.plist ~/Library/LaunchAgents/
launchctl load -w ~/Library/LaunchAgents/com.local.qwen-image-8b.plist   # 8B 优化服务
./scripts/launch-comfyui.sh                                             # ComfyUI + 开浏览器
```

### 5. 用工作流

把 `workflows/*.json` 拷到 `~/ComfyUI/user/default/workflows/`，
在 ComfyUI 侧栏 Workflows 里打开即可（两个文件里都自带中文「参数说明」面板）。

## 提示词优化节点

节点名：**提示词优化（LLM 导演）**（`PromptOptimizerLLM`，分类 `Qwen/提示词`）。

| 参数 | 默认 | 作用 |
|---|---|---|
| `text` | — | 你的想法/初稿（可接线，也可直接填） |
| `image`（可选输入） | — | 参考图；多模态模型会「看」它 |
| `api_url` | `http://127.0.0.1:8081/v1/chat/completions` | 任意 OpenAI 兼容端点，可改云端 |
| `api_key` | 空 | 留空自动读 `~/.llm-api-key` |
| `model` | `qwen3vl-8b-abl` | 本地 alias 或云端模型名 |
| `task_mode` | 自动判断 | 文生图 / 图像编辑 / 多图合成 |
| `prompt_max_chars` | 600 | 正向提示词字数上限（写进系统提示的软约束）|
| `max_tokens` | 1200 | API 输出 token 硬上限 |
| `temperature` | 0.7 | 发散程度 |
| `enable_thinking` | 关 | 关=快（按请求发 `chat_template_kwargs`）；开着思考内容也不会混进提示词 |

系统提示内置了一套图像提示词规则（参考图锚定、正向操作优先、精度拆解、
分节结构、负面精简），输出形如：

```
【正向提示词】
主体与锚点：蓝发少女，长卷发，湖蓝眼睛，深蓝女仆装配白色蕾丝，主色调蓝白……
动作与姿态：保持原站姿，双手自然垂放，表情温柔微笑……
环境与背景：背景替换为盛开的樱花树下，花瓣飘落，景深虚化……
光线与氛围：柔和暖白顶光，色温偏暖，阴影柔和，梦幻唯美薄雾感……
材质与细节：布料质感细腻，蕾丝轻微反光，头发丝滑，花瓣半透明……
风格与画质：二次元动漫风格，线条圆润，边缘融合平滑，色彩饱和度适中……
【负面提示词】
角色面部变形，发色或瞳色偏差，服装结构错乱，多余元素或水印，脏边……
```

> 不想优化时：选中节点按 `Ctrl+B` 禁用即可（想法原样进编码器）。

## 内存优化配方（M4 Pro 24GB 实测）

| 措施 | 效果 |
|---|---|
| unet 用 **GGUF Q4**（配 `ComfyUI-GGUF-Qwen3VL-TE`） | 加载 6920MB → **4197MB** |
| 启动加 `--cache-none`（与 `--cache-ram` 互斥） | 不缓存中间结果，跑完即释放 |
| 启动加 `--disable-smart-memory --force-fp16` | 模型用完自动卸载；fp16 计算 |
| 提示词服务 `--sleep-idle-seconds 60` | 空闲只占 ~36MB，被调用自动重载（约 15s）|
| 提示词服务 `-ctk q4_0 -ctv q4_0 -nkvo` | KV 减半且不占 GPU 锁定内存 |
| `-np 1` | 单槽独占上下文（默认 4 槽会把 16K 切成 4K/请求）|
| 同机只留一个 llama-server | 两个并存会互相拖慢到不可用（实测 prefill 掉到 20 tok/s）|

出图期间 free 最低约 30%（安全），跑完回到 80%+。

## 已踩过的坑（别再走一遍）

1. **HF 直连不通** → 走 hf-mirror；**单连接会被限速到几十 KB/s**，用 8 路 Range 并行下载（`scripts/parallel_dl.py`）。
2. **社区 GGUF 文本编码器报 `normalized_shape=[4096] ... [1,512,12288]`** → 是编码器转换缺视觉塔；装 `ComfyUI-GGUF-Qwen3VL-TE` 修复，或直接用 safetensors 版编码器。这个报错**会伪装成「量化 unet 不行」**。
3. **`Unknown model architecture!`** → city96/ComfyUI-GGUF 原版不认 2.1 的 DiT；同样由上面那个补丁解决。
4. **fp8 在 MPS 不支持**（`Undefined type Float8_e4m3fn`）；int8_convrot / GGUF 都能跑。
5. **bf16 unet 加载 13.6GB**，加编码器直接把 24GB 机器打到剧烈换页（240 秒/步）——`--force-fp16` 救不了（bf16/fp16 都是 2 字节），必须换量化版。
6. **HF 原始 VAE 尺寸对不上**（新分层结构，96 通道输入）→ 用 Comfy-Org 重打包件。
7. **图+文模式必须把 VAE 连到 `TextEncodeQwenImage21`**，参考图才会走 VAE 潜变量；空 latent 也由该节点输出（64 通道新格式，别接 EmptyLatentImage）。
8. **加速 LoRA「掉色」不是 LoRA 的问题**：提示词只写「角色不变」时颜色会漂；把配色写进去（"蓝色长卷发、深蓝女仆装"）就稳——这也是本仓库那个提示词优化节点的意义。
9. **粘贴图片**：先**点选图片节点**再 Ctrl+V（直接粘贴会新建节点，原节点仍为空 → 报「所需的媒体输入未选择文件」）；粘完等缩略图出来再点运行。
10. **autogrow 输入名从 1 开始**（`images.image_1`…`image_16`）；某些前端路径会生成 `images.image_0` → 报 `unexpected keyword argument`，连到已有插座即可。
11. **新装自定义节点后页面不认**：执行 `app.extensionManager.command.execute("Comfy.RefreshNodeDefinitions")` 或硬刷新。
12. **ComfyUI 跑完大图后 wired 内存残留**数百 MB~1GB+ → 重启 ComfyUI 回收。

## English TL;DR

A local Qwen-Image-2.1 kit for Apple Silicon (tested on M4 Pro / 24GB):
a low-memory ComfyUI recipe (GGUF Q4 unet + `--cache-none` + auto-unload),
a custom **prompt-optimizer node** that turns a rough idea (+ reference image)
into a structured, layered prompt using any OpenAI-compatible LLM
(local abliterated Qwen3-VL-8B by default), and two ready workflows
(text-to-image / image+text-to-image). ~2 min per 1024px image with the 8-step
turbo LoRA. All the gotchas we paid for are documented above.

## License

本项目的原创内容采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)，不向 Anthropic 及第 2 条所列的其他主体授权。模型权重各自遵循其原始许可（Qwen 系列为 qwen-research 等，见各自仓库）。

## 致谢

[ComfyUI](https://github.com/comfyanonymous/ComfyUI) ·
[city96/ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) ·
[pottokao-dotcom/ComfyUI-GGUF-Qwen3VL-TE](https://github.com/pottokao-dotcom/ComfyUI-GGUF-Qwen3VL-TE) ·
[Qwen](https://huggingface.co/Qwen/Qwen-Image-2.1) ·
[unsloth](https://huggingface.co/unsloth/Qwen-Image-2.1-GGUF) ·
[pottokao](https://huggingface.co/pottokao) ·
[Viggle](https://huggingface.co/Viggle/Qwen-Image-2.1-viggle-turbo) ·
[mradermacher](https://huggingface.co/mradermacher) · huihui-ai
