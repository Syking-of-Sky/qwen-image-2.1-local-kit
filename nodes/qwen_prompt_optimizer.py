"""
提示词优化节点（LLM 提示词导演）
================================

把「你的想法（+可选参考图）」发给一个 OpenAI 兼容的 API，让大模型按本机的
生图 Skill（ai-visual-prompt-director 的图像分支规则）产出**结构化提示词**，
输出限制可配置。默认指向本机 llama-server 上的破甲模型，也可改成任意
兼容 OpenAI 的云端 API（URL / Key / 模型名都在节点上可改）。

输出：
  - 正向提示词（STRING）→ 直接接 TextEncodeQwenImage21 的 prompt 输入
  - 负面提示词（STRING）→ 可接 negative_prompt 输入（不用也行）
"""

import base64
import io
import json
import os
import re
import urllib.error
import urllib.request

DEFAULT_NEGATIVE = "低质量，模糊，变形，畸变，多余肢体，文字，水印"

SYSTEM_TEMPLATE = """你是「AI 视觉提示词导演」，为文生图 / 图像编辑模型（当前目标模型：千问 Qwen-Image-2.1）撰写结构化提示词。
你的输出只有提示词本身，不写任何解释、客气话或标题之外的内容。

规则（来自本机生图 Skill）：
1. 判断任务：{task_mode}。若为「自动判断」，先自行判断属于：纯文生图 / 图像编辑（换背景、换天气、改材质、加特效、移除元素、改姿势）/ 多图合成。
2. 参考图锚定：若用户提供了参考图，先提取并锁定——主体身份、脸部与眼睛、发型发色、年龄观感、身体比例、服装结构、配饰、主色调、视角、姿态、光源方向、背景锚点。参考图只提供身份与结构，不复制其边框、拼贴、文字、水印或无关人物；多视图属同一主体。
3. 正向操作优先：每条写成「识别条件 → 操作结果」。先写要改变什么、改到什么状态、作用于哪里；再写方法、强度、方向、边界与融合方式。不要用大段「不要 / 严禁」代替正向描述；防护约束只留真正不能破坏的少数红线（身份、结构、光照、构图）。
4. 精度：把抽象要求拆成可观察属性——位置、形状、材质（粗糙度/反射/纹理）、光照（主光方向/软硬/色温/阴影）、画质（线条/边缘融合/噪点/细节层级）、空间层次。
5. 图为编辑任务时：明确「哪些保留、哪些改变」，保留项要具体到部位（例：角色脸型、发色、服装配色完全保留）。
6. 正向提示词用中文，按固定层次**分节**书写（总字数控制在 {prompt_max_chars} 字以内，信息密度优先）。
7. 分节顺序固定：主体与锚点 / 动作与姿态 / 环境与背景 / 光线与氛围 / 材质与细节 / 风格与画质。每节一行，格式「层次名：内容」；与本任务无关的层次可省略，但相关的层次必须写到具体可执行的程度——光线含方向/软硬/色温，材质含粗糙度/反射/纹理，环境含空间层次与景深，主体锚点含身份/外观/服装/配色。不要用「高质量」「精美」这类空话凑数。
8. 负面提示词短而有针对性（身份漂移、结构破坏、脏边、颜色偏差、多余元素、乱码水印），不超过 60 字。
9. 输出格式严格如下，不要添加任何其它文字：

【正向提示词】
<正向提示词内容>
【负面提示词】
<负面提示词内容>"""


def _resolve_api_key(api_key: str) -> str:
    if api_key and api_key.strip():
        return api_key.strip()
    for path in (os.path.expanduser("~/.llm-api-key"),):
        try:
            with open(path, "r", encoding="utf-8") as f:
                key = f.read().strip()
            if key:
                return key
        except OSError:
            pass
    return ""


def _normalize_url(url: str) -> str:
    url = (url or "").strip() or "http://127.0.0.1:8080/v1/chat/completions"
    if url.endswith("/chat/completions"):
        return url
    return url.rstrip("/") + "/chat/completions"


def _image_to_data_url(image) -> str:
    """ComfyUI IMAGE 张量（[B,H,W,C] 0~1）→ PNG data URL。只取第一帧。"""
    from PIL import Image as PILImage

    arr = (image[0].detach().cpu().numpy() * 255.0).clip(0, 255).astype("uint8")
    buf = io.BytesIO()
    PILImage.fromarray(arr).save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _parse_sections(content: str):
    """从模型回复里提取 正向/负面 两段；解析失败则整段当正向。"""
    pos = neg = None
    m = re.search(r"【正向提示词】\s*(.*?)(?=【负面提示词】|$)", content, re.S)
    if m:
        pos = m.group(1).strip()
    m = re.search(r"【负面提示词】\s*(.*?)$", content, re.S)
    if m:
        neg = m.group(1).strip()
    if not pos:
        pos = re.sub(r"【[^】]*】", " ", content).strip()
    if not neg:
        neg = DEFAULT_NEGATIVE
    # 去掉模型偶尔加上的引号/代码块围栏
    pos = pos.strip().strip("`").strip()
    neg = neg.strip().strip("`").strip()
    return pos, neg


class PromptOptimizerLLM:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {
                    "multiline": True,
                    "default": "写你的想法或初稿提示词（中文即可，可以很简单）",
                    "tooltip": "用户的想法 / 初稿；会和参考图一起发给配置的大模型做结构化重写",
                }),
                "api_url": ("STRING", {
                    "default": "http://127.0.0.1:8080/v1/chat/completions",
                    "tooltip": "OpenAI 兼容接口地址；默认=本机 llama-server（破甲模型）。可填云端，如 https://xxx/v1",
                }),
                "api_key": ("STRING", {
                    "default": "",
                    "tooltip": "留空 = 自动读取 ~/.llm-api-key；云端 API 直接填在这里",
                }),
                "model": ("STRING", {
                    "default": "qwen3.8-4b-abl",
                    "tooltip": "模型名：本地 llama-server 的 alias，或云端模型 id",
                }),
                "task_mode": (["自动判断", "文生图（纯文字出图）", "图像编辑（改背景/改材质/改姿势等）", "多图合成"], {
                    "default": "自动判断",
                    "tooltip": "告诉优化模型这是什么任务，写法不同",
                }),
                "prompt_max_chars": ("INT", {
                    "default": 600, "min": 60, "max": 2000, "step": 20,
                    "tooltip": "正向提示词字数上限（优化模型的输出约束之一）；放宽=细节更多，太长收益递减",
                }),
                "max_tokens": ("INT", {
                    "default": 1200, "min": 64, "max": 4096, "step": 32,
                    "tooltip": "API 层面的输出 token 上限（硬约束，防止输出失控）；要覆盖 prompt_max_chars 的字数并留余量",
                }),
                "temperature": ("FLOAT", {
                    "default": 0.7, "min": 0.0, "max": 1.5, "step": 0.05,
                    "tooltip": "采样温度：低=稳定保守，高=更有想象力",
                }),
                "timeout_sec": ("INT", {
                    "default": 300, "min": 10, "max": 1800, "step": 10,
                    "tooltip": "等待 API 返回的秒数上限（本地 CPU 推理较慢，给足）",
                }),
                "enable_thinking": ("BOOLEAN", {
                    "default": False,
                    "tooltip": "让优化模型先「思考」再回答。默认关（快、省 token）；复杂的构图改写可打开。仅对支持的端点（llama.cpp / vLLM）发送该参数",
                }),
            },
            "optional": {
                "image": ("IMAGE",),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("正向提示词", "负面提示词")
    FUNCTION = "optimize"
    CATEGORY = "Qwen/提示词"
    DESCRIPTION = "调用 LLM（默认本地破甲模型）把想法(+参考图)重写成结构化生图提示词；API/URL/模型名/输出上限均可配置。"

    def optimize(self, text, api_url, api_key, model, task_mode, prompt_max_chars,
                 max_tokens, temperature, timeout_sec, enable_thinking=False, image=None):
        system = SYSTEM_TEMPLATE.format(task_mode=task_mode, prompt_max_chars=prompt_max_chars)

        content = []
        content.append({"type": "text", "text": (text or "").strip() or "（用户没有写想法，请根据参考图给出通用高质量提示词）"})
        if image is not None:
            try:
                content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(image)}})
            except Exception as exc:  # 编码失败就不带图
                print(f"[PromptOptimizer] 参考图编码失败，改为纯文本请求: {exc}")

        payload = {
            "model": (model or "").strip() or "qwen3.8-4b-abl",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content if len(content) > 1 else content[0]["text"]},
            ],
            "max_tokens": int(max_tokens),
            "temperature": float(temperature),
            "stream": False,
        }
        if not enable_thinking:
            # 按请求关思考（llama.cpp / vLLM 支持）；开启时不发此字段，交给服务端默认值
            payload["chat_template_kwargs"] = {"enable_thinking": False}

        url = _normalize_url(api_url)
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {_resolve_api_key(api_key)}"} if _resolve_api_key(api_key) else {}),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=float(timeout_sec)) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:500]
            raise RuntimeError(f"[PromptOptimizer] API 返回 {exc.code}：{detail}") from exc
        except Exception as exc:
            raise RuntimeError(f"[PromptOptimizer] 调用 {url} 失败：{exc}") from exc

        try:
            reply = body["choices"][0]["message"]["content"]
        except Exception as exc:
            raise RuntimeError(f"[PromptOptimizer] 无法解析回复结构：{json.dumps(body, ensure_ascii=False)[:400]}") from exc

        if isinstance(reply, list):  # 某些服务返回分段内容
            reply = "\n".join(part.get("text", "") for part in reply if isinstance(part, dict))

        reasoning = body["choices"][0]["message"].get("reasoning_content")
        if reasoning:
            print(f"[PromptOptimizer] 模型思考了 {len(reasoning)} 字（已忽略，不计入提示词）")
        # 兜底：万一思考内容混进正文，剥掉  thinking…<｜end▁of▁thinking｜>
        reply = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", reply or "", flags=re.S).strip()

        positive, negative = _parse_sections(reply or "")
        print("=" * 30 + " [PromptOptimizer] 模型回复 " + "=" * 30)
        print(reply)
        print("=" * 30 + " [PromptOptimizer] 解析结果 " + "=" * 30)
        print(f"正向({len(positive)}字): {positive[:200]}")
        print(f"负面({len(negative)}字): {negative[:100]}")
        return (positive, negative)


NODE_CLASS_MAPPINGS = {"PromptOptimizerLLM": PromptOptimizerLLM}
NODE_DISPLAY_NAME_MAPPINGS = {"PromptOptimizerLLM": "提示词优化（LLM 导演）"}
