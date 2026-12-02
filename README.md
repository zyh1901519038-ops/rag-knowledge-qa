# Hybrid RAG 知识库与检索调试工作台

[![CI](https://github.com/zyh1901519038-ops/rag-knowledge-qa/actions/workflows/ci.yml/badge.svg)](https://github.com/zyh1901519038-ops/rag-knowledge-qa/actions/workflows/ci.yml)
[![Live Demo](https://img.shields.io/badge/Live_Demo-Render_Online-46E3B7?logo=render&logoColor=white)](https://rag-knowledge-qa-nzvw.onrender.com)

> **公网在线体验（免登录、免填 API Key）**：👉 **[https://rag-knowledge-qa-nzvw.onrender.com](https://rag-knowledge-qa-nzvw.onrender.com)**
> *(预置 3 套技术文档，支持直接提问、点击引用高亮原文、展开 X 光检索透视面板与 4 策略 Eval 看板；免费托管实例休眠后首次打开约需 30 秒唤醒。)*

面向技术文档的问答、检索调试和离线评测工作台。启动后可直接查询 RK3568 Linux 驱动排障、Coding Agent 运行时、微服务网关 SLA 三套预置资料。

## 界面预览

### 1. 智能问答工作台与检索链路 X 光透视

精确错误码流式问答、内联 `[1]` 引用高亮回溯原文，以及右侧 BM25 / Vector / RRF / Rerank 分阶段耗时、排名与重排特征分拆。

![智能问答工作台与检索 X 光透视](docs/screenshots/01-chat-xray.png)

### 2. 知识库管理与结构感知切分预览

预置知识库只读保护、自定义文档上传前切分参数调节，以及按标题层级、行号、字符区间与重叠窗口展示的 chunk 列表。

![知识库管理与切分预览](docs/screenshots/02-knowledge-chunks.png)

### 3. Eval 4 策略评测对比看板

Vector-only、BM25-only、Hybrid RRF、Hybrid + Rerank 四策略核心质量指标 SVG 柱状图、P50/P95 检索延迟分布与逐题 Bad-case 透视。

![Eval 4 策略评测对比看板](docs/screenshots/03-eval-dashboard.png)

## 从一个错误码开始

1. 在问答工作台输入 `ERR_RK3568_I2C_NACK_0x12`。打开首条引用，查看命中的文档片段和位置。
2. 在 X-Ray 面板比较 BM25、向量召回、RRF 融合和重排的排名、分数与耗时。切换策略即可对照同一问题的检索结果。
3. 在知识库页预览 PDF、Markdown 或源代码的分块。在评测页运行四策略矩阵，检查失败案例并下载 Markdown 或单文件 HTML 报告。

## 系统架构

```mermaid
flowchart LR
    UI["React / TypeScript · 问答、知识库、评测"] <-->|"同源 JSON / POST SSE"| API["FastAPI · 7860"]
    API --> Ingest["解析与结构化分块"]
    Ingest --> DB[("SQLite WAL · 文档、分块、向量、历史")]
    API --> Retrieval["HybridRetriever"]
    DB --> Retrieval
    Retrieval --> BM25["BM25 关键词"]
    Retrieval --> Vector["向量相似度"]
    BM25 --> RRF["RRF 排名融合"]
    Vector --> RRF
    RRF --> Rerank["启发式重排 / 外部重排"]
    Rerank --> Chat["引用、证据阈值拒答、离线摘录或 LLM"]
    Chat --> API
    API --> Eval["EvalRunner · 24 题 × 4 策略"]
    Eval --> Retrieval
    Eval --> DB
    Eval --> Report["Markdown / HTML"]
```

启动时幂等初始化 SQLite WAL 和预置资料。文档分块保留标题、页码或行号，可从答案引用回查原文。默认使用确定性的本地向量投影与启发式重排，离线回答从命中片段摘录证据。问答可选接入 OpenAI 兼容服务。

公网 Demo 模式保护预置资料，按客户端 IP 限制请求，约束上传大小、分块数量、自定义文档数和服务端 LLM 日预算。BYOK 凭据保存在页面内存中，随单次聊天请求通过请求头传递到后端，刷新页面即清除。演示实例共享资料和历史，请使用公开或测试内容。

## 24 题 × 4 策略实测

2026-12-02 在 Windows、Python 3.12.14、AMD Ryzen 9 7945HX 上，通过真实 `POST /api/eval/run` 运行 96 个检索案例。使用全新 SQLite WAL 库中的 3 套预置资料、17 个分块、`local_proj_384` 离线确定性 Embedding 和 `heuristic_cross` 重排。参数为 `top_k=5`、`min_rerank_score=0.22`，整轮评测耗时 1,123.821 ms。

| 策略 | Recall@3 | Recall@5 | MRR | Refusal Accuracy | Citation Faithfulness | P95 检索延迟 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vector_only` | 69.44% | 69.44% | 0.5463 | 75.00% | 73.61% | 12.807 ms |
| `bm25_only` | 77.78% | 77.78% | 0.7778 | 83.33% | 79.17% | 9.102 ms |
| `hybrid_rrf` | 97.22% | 100.00% | 0.9352 | 91.67% | 93.06% | 14.004 ms |
| `hybrid_rerank` | 97.22% | 100.00% | 0.9722 | 91.67% | 93.06% | 15.569 ms |

Recall 与 MRR 对可回答题聚合，拒答准确率与引用忠实度覆盖全部题。引用忠实度以引用序号合法性和黄金关键词覆盖计分。P95 按每题检索调用耗时计算，随机器和负载变化。本轮重排较 RRF 提高 MRR，Recall@5 持平，P95 增加约 1.56 ms。

使用只含预置资料的新库启动后，在评测页运行默认矩阵，或执行以下命令。响应包含逐题结果和报告下载所需的 `summary.run_id`。

```bash
curl -fsS http://127.0.0.1:7860/api/eval/run -H 'Content-Type: application/json' -d '{}'
```

## 本地运行

有 Docker 时，从仓库根目录执行以下命令。服务使用容器内 SQLite，容器停止后删除临时数据。

```bash
docker build -t hybrid-rag .
docker run --rm -p 7860:7860 hybrid-rag
```

也可使用 Node.js 22 和 uv 本地运行。以下命令从仓库根目录执行，预置资料与离线问答无需配置密钥。

```bash
npm --prefix web ci
npm --prefix web run build
cd backend
uv sync --locked --python 3.12 --dev
uv run uvicorn app.main:app --host 127.0.0.1 --port 7860
```

打开 `http://127.0.0.1:7860`。需要本地模拟公网配置时，将根目录 `.env.example` 复制为 `backend/.env`。前端开发时可在另一个终端运行 `npm --prefix web run dev`，Vite 会代理 `/api` 到 7860。

## 公网部署

### Render Free

1. 创建 **Web Service**，连接含本仓库文件的 Git 仓库和分支。
2. 选择 **Docker** 和 **Free**，使用仓库根目录的 `Dockerfile`。环境变量设置 `PORT=7860`，Health Check Path 填 `/api/health`。
3. 部署完成后打开 `onrender.com` 地址。Free 实例会休眠并使用临时文件系统，重启后会重新导入预置资料。[Render Web Services](https://render.com/docs/web-services) · [Render Free 限制](https://render.com/docs/free)

### Hugging Face Docker Spaces

1. 创建一个 Public Space，SDK 选择 **Docker**，硬件选择 **CPU Basic**。
2. 将仓库内容发布到 Space 仓库根目录，保留本 README 的 `sdk: docker` 和 `app_port: 7860`。Space 会使用根目录 Dockerfile 自动构建。
3. 构建后打开 `hf.space` 地址。CPU Basic 本身无按小时费用，但按当前 Hugging Face 规则，新建 Docker Space 需要符合条件的付费账号或组织计划。默认文件系统为临时存储。[Docker Spaces](https://huggingface.co/docs/hub/en/spaces-sdks-docker) · [账户与硬件规则](https://huggingface.co/docs/hub/en/spaces-overview)

Docker 镜像默认启用 `PUBLIC_DEMO_MODE=true`。若需在线模型，在平台的 Secrets 中设置服务端密钥，或在问答页面临时使用 BYOK。

## API 概览

| 方法与路径 | 用途 |
| --- | --- |
| `GET /api/health`、`GET /api/demo/status` | 服务状态、模型标识、文档数、Demo 配额 |
| `GET /api/docs`、`GET /api/docs/{doc_id}` | 文档列表、原文切片与位置，列表亦可通过 `/api/documents` 获取 |
| `POST /api/docs/preview-chunks`、`POST /api/docs/upload` | 分块预览与索引写入 |
| `POST /api/chat/stream` | SSE 依次发送 `trace`、`citations`、零到多个 `delta`、`done`，流内失败发送 `error` |
| `POST /api/eval/run`、`GET /api/eval/runs` | 运行真实检索评测、查询历史 |
| `GET /api/eval/runs/{run_id}/report?format=md\|html` | 下载评测报告 |

交互式 API 文档位于 `/api/swagger`。字段与事件定义见 [API 契约](docs/api-contract.md)。

## 验证

CI 在 Ubuntu 与 Windows 分别运行 Python 3.12 和 Node.js 22 检查。后端执行 `uv run ruff check app tests` 与 `uv run pytest -v`。前端执行 `npm ci`、`npx tsc --noEmit`、`npm run test` 与 `npm run build`。集成测试通过真实 SQLite 与检索器覆盖预置库重启、精确码引用、域外拒答、评测持久化与导出、Demo 限流和 BYOK 请求隔离。
