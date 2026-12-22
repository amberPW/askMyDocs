<div align="center">

# AskMyDocs

### 有据可查的 AI 知识库 · RAG + 流式 Agent

把散落的文档，变成可检索、可引用、会流式回答的知识工作台。

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791?logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=1c2823)
![License](https://img.shields.io/badge/License-MIT-c8633e)

[功能亮点](#功能亮点) · [效果预览](#效果预览) · [架构设计](#架构设计) · [快速开始](#快速开始) · [API](#api-一览) · [测试](#测试与验证) · [简历写法](#简历项目描述参考)

</div>

---

AskMyDocs 是一个可直接运行的全栈 RAG 知识库项目：

- **文档入库**：上传 PDF / DOCX / Markdown / TXT / HTML，后台完成文本解析、章节识别、重叠切片、向量化，并写入 PostgreSQL。
- **单路向量检索**：只使用 **pgvector** 余弦相似度 + HNSW 近似最近邻索引，不做关键词检索、不做多路融合；检索 SQL 清晰可讲。
- **手写 Agent 循环**：不依赖 LangChain / LlamaIndex，自己实现「流式调用模型 → 收集 tool_calls → 执行检索工具 → 回填 tool 消息 → 继续推理」的完整循环。
- **带引用的 SSE 流式回答**：模型输出通过 SSE 实时推送；回答里的 `[1]` 可以点开，看到来源文档、章节/页码、原文片段和余弦相似度。
- **本地持久化**：知识库、文档、切片向量、对话、引用、Agent 轨迹与 Token 统计全部写入 PostgreSQL；Docker 使用命名卷持久化数据库和上传文件。
- **零密钥演示模式 + 真实模型**：开箱即用（内置哈希向量与摘录式 mock Agent），也可以接入 DeepSeek / OpenAI / 硅基流动 / Ollama 等 OpenAI 兼容服务。
- **完整工程化**：版本化 SQL 迁移、后台入库任务恢复、SSE 取消、失败文档重试、Docker Compose、Windows PowerShell 脚本、CI、单测/集成测试/Playwright 端到端用例。

> 说明：需求中提到的 “ogvector” 在本项目中按 **pgvector** 实现。

## 效果预览

截图使用仓库自带的 `sample-docs/` 示例文档，在**零密钥演示模式**下截取；配置真实模型后，回答会由大模型基于检索片段生成。

### 文档与向量索引

![文档与向量索引](docs/screenshots/docs.png)

### 带来源的流式问答

![带引用来源的问答](docs/screenshots/chat.png)

### 首页与自适应建议

![AskMyDocs 首页](docs/screenshots/home.png)

<details>
<summary>移动端适配预览</summary>

![移动端首页](docs/screenshots/mobile.png)

</details>

## 功能亮点

| 模块 | 能力 |
| --- | --- |
| 知识库 | 多知识库切换、新建、重命名、删除（至少保留一个）、文档与向量计数 |
| 文档 | 拖拽/批量上传、格式与大小校验、SHA-256 去重、PDF 页码 / Markdown 与 DOCX 章节元数据 |
| 入库 | 后台异步处理、分状态（排队 / 处理中 / 就绪 / 失败）、失败原因展示、重试、重建索引、重启后恢复未完成任务 |
| 切片 | 按页面/章节分组，先按语义边界切分，再做字符重叠；默认 800 字符窗口、120 字符重叠 |
| 检索 | 仅一路 pgvector 余弦检索；按 `kb_id` 与文档就绪状态过滤；`HNSW` 索引；相似度阈值与 top-k 可配置 |
| Agent | 流式 tool_calls 累积、参数校验、未知工具/JSON 错误容错、多轮检索、步数上限强制收尾 |
| 引用 | 每个 chunk 在单次 run 内获得稳定编号 `[n]`；最终只持久化回答里真正引用到的片段 |
| 流式 | `run.started` / `agent.step` / `tool.*` / `message.delta` / `citations` / `run.completed` 等事件；支持停止生成 |
| 会话 | 多轮对话、自动标题、重命名、删除、页面刷新后恢复最近知识库与对话 |
| 体验 | 引用点击展开并高亮、原文引用面板、Agent 检索轨迹、回答复制、错误提示、响应式侧栏、键盘可达 |

## 技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | React 19、TypeScript、Vite 6、TanStack Query、lucide-react、自研 SSE 解析器、纯手写 CSS 设计系统 |
| 后端 | Python 3.12+、FastAPI、SQLAlchemy 2（async）、asyncpg、Pydantic v2、httpx |
| 数据库 | PostgreSQL 16 + pgvector（`vector(1024)`、`vector_cosine_ops` HNSW 索引） |
| 文档解析 | pypdf、python-docx、BeautifulSoup4、charset-normalizer |
| 模型接入 | OpenAI 兼容的 `POST /chat/completions`（流式）与 `POST /embeddings`；内置零密钥 Mock LLM / Hash Embedding |
| 运维 | Docker 多阶段构建、Docker Compose（db/backend/frontend）、Nginx 反向代理、GitHub Actions |
| 测试 | pytest、pytest-asyncio、真实 PostgreSQL + pgvector 集成测试、Vitest、Playwright |

## 架构设计

```mermaid
flowchart TB
    subgraph Browser["Browser · React 19 + Vite"]
        Chat["对话 / 引用面板 / 停止生成"]
        Docs["文档管理 / 上传 / 轮询状态"]
    end

    subgraph Backend["FastAPI · 单 worker"]
        API["REST API"]
        Runtime["SSE Runtime<br/>事件编码 · 取消 · 持久化"]
        Agent["手写 Agent Loop<br/>max_steps = 4"]
        Ingest["Ingestion Pipeline<br/>parse → chunk → embed"]
        Retrieve["RetrievalService<br/>唯一检索路径"]
        Registry["Citation Registry<br/>chunk_id → [n]"]
    end

    PG[("PostgreSQL 16<br/>+ pgvector / HNSW")]
    LLM["LLM 服务<br/>OpenAI-compatible / mock"]
    EMB["Embedding 服务<br/>OpenAI-compatible / hash"]

    Chat -->|"REST + POST SSE"| API
    Docs -->|"上传 / 状态轮询"| API
    API --> Ingest --> EMB
    Ingest -->|"chunks.embedding"| PG
    API --> Runtime --> Agent
    Agent -->|"tool_calls"| Retrieve
    Retrieve --> EMB
    Retrieve -->|"ORDER BY embedding <=> query"| PG
    Retrieve --> Registry
    Agent --> LLM
    Runtime -->|"messages / citations / trace"| PG
```

### 1. 入库流水线

入口在 `backend/app/services/ingestion.py`，上传接口只负责校验并落盘，然后调度后台任务，不会阻塞响应：

1. **解析**（`document_parser.py`）
   - Markdown：YAML front matter、多级标题栈、代码块（代码块里的 `#` 不会被误判为标题）。
   - PDF：`pypdf` 逐页提取文本，记录 `page_start = page_end = 页码`；扫描件没有文本层时会明确失败并提示不支持 OCR。
   - DOCX：按文档流读取段落与表格，识别 `Heading N` / `标题 N` 样式，记录章节路径。
   - HTML：去除 `script/style/nav/...`，读取标题、正文、列表、表格。
   - TXT：编码探测（UTF-8 / UTF-16 / charset-normalizer）。
2. **切片**（`chunker.py`）
   - 相邻的 `(page, section)` 块合并为一个逻辑组。
   - 超长文本按 `\n\n → \n → 。 → ； → 空格` 等分隔符优先在边界处切分；不足全文窗口的保留整段。
   - 相邻窗口保留 `chunk_overlap` 字符重叠；每个切片记录 `page_start/page_end/section/token_count/metadata`。
3. **向量化**（`embeddings.py`）
   - 输入格式：`文档标题 / 章节\n切片正文`，把标题和章节信息带入向量。
   - 支持 OpenAI 兼容 `/embeddings`（批处理、超时、退避重试、维度校验），或离线 `HashEmbeddingClient`（字符 n-gram 特征哈希，确定性、无依赖、**非语义模型**）。
4. **入库**（SQLAlchemy async transaction）
   - 旧切片先清理，新切片与 `documents.status = ready`、`chunk_count` 一起提交，避免半成品被检索。
   - 失败信息写入 `documents.error_message`，支持重试或重新上传；服务启动时会把 `queued/processing` 的文档重新排队。

### 2. 单路向量检索：只有 pgvector 一条路

`backend/app/services/retrieval.py` 里只有一条检索路径：

```sql
SELECT c.id, c.document_id, c.content, c.section, c.page_start, c.page_end,
       d.title,
       1 - (c.embedding <=> :query_vec) AS score
FROM chunks c
JOIN documents d ON d.id = c.document_id
WHERE c.kb_id = :kb_id
  AND d.status = 'ready'
ORDER BY c.embedding <=> :query_vec
LIMIT :k;
```

对应索引（`001_init.sql`）：

```sql
CREATE INDEX chunks_embedding_hnsw_idx
    ON chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);
```

- 没有 `tsvector` / BM25 分支，没有 RRF 融合，也没有第二路召回。
- `top_k` 限制在 1–8；`RAG_MIN_SCORE` 是余弦相似度下限，低于阈值的片段不会交给 Agent。
- 零密钥演示模式使用哈希向量，余弦数值天然偏低，因此当 `EMBEDDING_PROVIDER=hash` 时会自动把下限放宽到 `0.08`；真实 Embedding 模型使用你配置的 `RAG_MIN_SCORE`。
- 切换 `EMBEDDING_MODEL` 后必须确保 `EMBEDDING_DIM` 等于真实输出维度。迁移文件中的 `vector({{EMBEDDING_DIM}})` 在首次迁移时固化；启动时校验列类型，不一致会给出明确报错，需重建数据库后重新入库。

### 3. 手写 Agent 循环

核心在 `backend/app/services/agent.py`，没有使用任何 Agent / Chain 框架：

```text
messages = [system prompt, ...history, current user message]

for step in 1..AGENT_MAX_STEPS:
    stream LLM(messages, tools=[search_knowledge_base])
    content delta ──► SSE message.delta
    accumulate tool_call deltas by index
    if tool_calls:
        append assistant(tool_calls) to messages
        for each tool call:
            validate JSON + tool name + query + top_k
            results = RetrievalService.search(kb_id, query)   # pgvector only
            register results in CitationRegistry
            append tool(result with citation_no) to messages
            emit tool.started / tool.completed
        continue
    else:
        return final answer

# still asking for tools after the budget:
force one tool-free completion, then return
```

细节：

- 支持一次响应里多个 tool calls（按 `index` 累积，兼容分片的 `name` 与 `arguments`）。
- 工具参数非法、未知工具、检索异常都会被转换成 `tool` 消息里的错误并继续循环，不会让整条 SSE 崩溃。
- 模型在 tool call 之前输出的过程性文字会通过 `message.reset` 事件从最终回答中移除，避免污染引用。
- 如果达到最大检索步数仍在请求工具，会追加一条“不要再调用工具”的消息，发起最终的无工具总结。

### 4. 引用链与持久化

`CitationRegistry` 为每次 run 维护 `chunk_id → citation_no`：

- 第一次检索到某个 chunk 时编号（如 `[1]`）；同一 chunk 再次被检索到复用原编号，不重复建引用。
- 工具结果中带有 `citation_no`、标题、定位信息和截断后的正文，模型据此在句末写 `[n]`。
- 回答结束后，`RunAccumulator.used_citations()` 扫描最终文本里出现的 `[n]`，**只把真正引用到的片段**写入 `messages.citations`（JSONB）；无关片段不进入引用列表。
- 每一步检索的 `query/top_k/result_count/duration_ms/error` 写入 `messages.trace`；Token 估算/用量写入 `messages.usage`。
- 最终消息同时持久化 `content/status(*)`；刷新页面后看到的回答、引用和检索过程都来自数据库，而不是浏览器缓存。

`(*) status` 可为 `completed` / `stopped` / `failed` / `streaming`。服务重启会把遗留的 `streaming` 标记为失败；客户端主动停止时，服务端把已生成部分保存为 `stopped`。

### 5. SSE 事件协议

`POST /api/conversations/{conversation_id}/messages` 返回 `text/event-stream`。浏览器使用 `fetch` + `ReadableStream` 读取（`EventSource` 不支持带 JSON body 的 POST）。每个事件帧格式为：

```text
event: message.delta
data: {"delta":"员工每年享有 ","step":2}

```

| 事件 | 说明 |
| --- | --- |
| `run.started` | 返回 `run_id`、会话 ID、user/assistant 消息 ID |
| `agent.step` | 新的推理步骤开始；`final: true` 表示预算耗尽后的强制收尾 |
| `tool.started` | 检索开始：工具 ID、`query`、`top_k`、步骤号 |
| `tool.completed` | 检索结束：命中数、新注册的引用、耗时、trace、错误（如有） |
| `message.delta` | 回答文本增量（前端逐片追加） |
| `message.reset` | 丢弃本步骤中 tool call 之前的过程性文字 |
| `citations` | 最终实际引用到的来源数组 |
| `run.completed` | 成功结束；此时数据库已完成最终持久化 |
| `run.stopped` | 用户取消 / 主动停止；已保存部分内容 |
| `run.error` | 模型或服务错误，带有可展示的 `message` |

取消与断线：

- 前端“停止生成”调用 `POST /api/runs/{run_id}/cancel`，Agent 在每个流式事件、每个工具调用前检查协作取消标记，并走正常的 `run.stopped` 持久化路径。
- 浏览器中断连接时，SSE runtime 捕获 `asyncio.CancelledError`，在 `anyio.CancelScope(shield=True)` 中把已生成内容写回数据库，避免留下永久 `streaming` 的消息。
- 运行注册表 `RUNS` 是进程内字典，因此后端/Docker 默认只跑一个 uvicorn worker。要水平扩展到多 worker，应把取消信号移到 Redis/pub-sub 等外部存储。

### 6. 数据模型

定义见 `backend/app/db/migrations/001_init.sql` 与 `backend/app/models.py`：

| 表 | 关键字段 |
| --- | --- |
| `knowledge_bases` | `id`, `name`, `description`, 时间戳 |
| `documents` | `kb_id`, `filename`, `title`, `mime_type`, `size_bytes`, `sha256`, `stored_path`, `status`, `error_message`, `page_count`, `chunk_count`；`(kb_id, sha256)` 唯一 |
| `chunks` | `document_id`, `kb_id`, `chunk_index`, `content`, `token_count`, `page_start`, `page_end`, `section`, `metadata`, `embedding vector({{EMBEDDING_DIM}})` |
| `conversations` | `kb_id`, `title`, 时间戳 |
| `messages` | `conversation_id`, `role`, `content`, `status`, `citations jsonb`, `trace jsonb`, `usage jsonb`, 时间戳 |
| `schema_migrations` | 已应用的 SQL 迁移版本 |

数据库迁移由 `backend/app/db/migrations.py` 在应用启动时自动执行：按文件名排序、在事务中经 PostgreSQL advisory lock 互斥应用、逐条执行 SQL，无需单独安装 Alembic。

## 快速开始

### 方式一：Docker Compose（推荐，一条命令启动全栈）

前置条件：Docker Desktop（Windows / macOS）或 Docker Engine + Compose v2（Linux）。

```powershell
# 1. 准备环境变量（Windows PowerShell；macOS/Linux 用 cp .env.example .env）
Copy-Item .env.example .env

# 2. 构建并启动 db（pgvector/pgvector:pg16）+ backend + frontend
docker compose up --build -d

# 3. 查看状态，等待各服务 healthy
docker compose ps
```

打开 <http://localhost:8080>：

1. 进入“文档管理”，上传 `sample-docs/` 中的示例文档（可一次多选 4 个文件）。
2. 等文档状态从“解析与向量化中”变为“可检索”。
3. 回到对话页，点击自适应建议卡片，或输入问题，例如：
   - `员工每年有几天带薪年假？可以结转吗？`
   - `差旅报销需要在多少天内提交？`
   - `退款审核通过后多久到账？`
4. 点击回答里的引用编号，查看原文片段与相似度。

持久化与清理：

```powershell
docker compose logs -f backend          # 查看后端日志
docker compose down                     # 停止，保留 postgres_data / uploads_data 卷
docker compose down -v                  # 停止并删除数据库、上传文件等全部数据
```

后端接口文档：<http://localhost:8080/api/docs>。

#### 接入真实模型

`.env.example` 的默认配置是零密钥演示模式：`LLM_PROVIDER=mock` + `EMBEDDING_PROVIDER=hash`。
它适合在**没有 API Key** 的情况下体验完整工程链路，但不是语义检索，回答也只是摘录拼接。

把 `.env` 改成下面这组（DeepSeek 对话 + 硅基流动 `BAAI/bge-m3` 向量，国内可直连）就是一个真正的语义 RAG：

```dotenv
LLM_PROVIDER=openai
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat
LLM_API_KEY=sk-your-deepseek-key

EMBEDDING_PROVIDER=openai
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_API_KEY=sk-your-siliconflow-key
EMBEDDING_DIM=1024
```

```powershell
docker compose up -d                    # 重新创建 backend 容器使新环境变量生效
```

其他兼容方式：

- **OpenAI**：`LLM_BASE_URL=https://api.openai.com/v1`、`LLM_MODEL=gpt-4o-mini`、`EMBEDDING_MODEL=text-embedding-3-small`、`EMBEDDING_DIM=1536`。
- **Ollama**（本机模型）：把 `.env` 里的 Base URL 设为 `http://host.docker.internal:11434/v1`，`LLM_API_KEY=ollama`、`EMBEDDING_API_KEY=ollama`；示例值见 `.env.example` 末尾。`nomic-embed-text` 的维度为 `768`，`bge-m3` 为 `1024`。
- 任何 OpenAI 兼容网关都可以，只要支持流式 `chat/completions`、tool calls 和 `embeddings`。

> ⚠️ 向量维度在首次迁移时固化。若从默认的 1024 维切换到 1536/768 维的模型，或重新入库旧数据，请清空数据卷后重启：
>
> ```powershell
> docker compose down -v
> docker compose up --build -d
> ```
>
> 修改维度但未重建数据库时，后端启动会给出 `SchemaDimensionMismatch` 错误提示，而不是悄悄返回错误结果。

### 方式二：Windows 本地开发（前后端本机运行，数据库可用 Docker 只起 db）

前置条件：Python 3.12+（本项目在 3.13 上验证通过）、Node.js 20.19+ 或 22+、以及 PostgreSQL 16 + pgvector，或 Docker Desktop（只用来启动数据库容器）。

```powershell
# 只启动数据库（如果你已经有本机 PostgreSQL 16 + pgvector，可跳过，并确保 .env 的 DATABASE_URL 指向它）
Copy-Item .env.example .env
docker compose up -d db

# 创建 backend/.venv、安装后端与前端依赖（首次需要）
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1

# 同时启动 FastAPI (127.0.0.1:8000) 与 Vite (127.0.0.1:5173)
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1
```

打开 <http://127.0.0.1:5173>。Vite 会把 `/api` 代理到 `http://127.0.0.1:8000`。

手动命令：

```powershell
# 终端 1 — 后端
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 终端 2 — 前端
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

- 本地运行时 `DATA_DIR=./data` 相对后端工作目录解析，因此上传文件在 `backend/data/uploads/`（已被 `.gitignore` 忽略）。通过 Docker 运行时在 `uploads_data` 卷内。
- 如果 `python` 不在 PATH 或不是 3.12+，可执行 `.\scripts\setup.ps1 -Python "C:\Path\To\Python312\python.exe"`。
- `scripts\dev.ps1 -Reload` 可开启 uvicorn 热重载。
- 如果不用 Docker 也不想装本地 PostgreSQL：安装 PostgreSQL 16，创建数据库 `askmydocs` 与用户 `askmydocs`，在该库执行 `CREATE EXTENSION vector;`，再把 `.env` 的 `DATABASE_URL` 改成对应连接串即可。

### 冒烟验证

后端启动后（Docker 全栈用 `http://127.0.0.1:8080`，本地开发用 `http://127.0.0.1:8000`），可以用仓库自带的黑盒脚本走完整链路：创建临时知识库 → 上传示例文档 → 等待索引 → SSE 提问 → 校验引用与数据库持久化 → 清理：

```powershell
# 本地开发（使用后端虚拟环境中的 httpx；脚本默认服务地址为 127.0.0.1:8000）
backend\.venv\Scripts\python.exe backend\scripts\smoke_test.py

# Docker 全栈
backend\.venv\Scripts\python.exe backend\scripts\smoke_test.py --base-url http://127.0.0.1:8080
```

## 配置说明

常用环境变量（完整列表见 `.env.example`）：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `LLM_PROVIDER` | `mock` | `mock` 或 `openai` |
| `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` | DeepSeek 示例值 / 空 | 对话模型连接；`openai` 时必填 Key |
| `EMBEDDING_PROVIDER` | `hash` | `hash`（演示）或 `openai` |
| `EMBEDDING_BASE_URL` / `EMBEDDING_MODEL` / `EMBEDDING_API_KEY` | 硅基流动示例值 / 空 | 向量模型连接 |
| `EMBEDDING_DIM` | `1024` | 向量维度；必须与模型真实输出一致，首次迁移后固定 |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `800` / `120` | 切片窗口与重叠字符数（`overlap < size`） |
| `AGENT_MAX_STEPS` | `4` | 最大检索/工具调用轮数 |
| `RAG_TOP_K` / `RAG_TOOL_MAX_TOP_K` | `5` / `8` | 默认返回片段数；工具可请求的上限 |
| `RAG_MIN_SCORE` | `0.18` | 余弦相似度下限（hash 演示模式会自动放宽到 0.08） |
| `MAX_UPLOAD_MB` | `20` | 单文件大小上限（若调整到 25 MB 以上，需同步调整 `frontend/nginx.conf` 的 `client_max_body_size`） |
| `CHAT_HISTORY_LIMIT` | `12` | 带进 Agent 的历史消息条数上限 |
| `POSTGRES_PASSWORD` | `askmydocs` | Compose 数据库密码；仅本地使用，生产请修改并妥善保管 `.env` |
| `APP_PORT` | `8080` | Compose 对外暴露的前端端口 |
| `DATABASE_URL` | 本地连接串 | 本地运行时使用；Compose 内部固定指向 `db:5432` |
| `DATA_DIR` | `./data` | 本地上传文件存储目录 |

密钥只通过 `.env` / 环境变量注入，不要提交 `.env`；仓库只包含 `.env.example`。

## API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 数据库连接 + pgvector 扩展检查 |
| `GET` | `/api/status` | 模型/Embedding/切片/检索配置摘要，不泄露密钥 |
| `GET` / `POST` | `/api/kbs` | 知识库列表 / 新建 |
| `GET` / `PATCH` / `DELETE` | `/api/kbs/{kb_id}` | 知识库详情 / 更新 / 删除（至少保留一个） |
| `POST` | `/api/kbs/{kb_id}/search` | 用单路向量检索预览结果（不经 LLM，适合调试检索质量） |
| `GET` / `POST` | `/api/kbs/{kb_id}/documents` | 文档列表 / 上传（`multipart/form-data`，字段名 `file`） |
| `POST` | `/api/documents/{document_id}/reindex` | 重新切片与向量化（失败文档也可重试） |
| `DELETE` | `/api/documents/{document_id}` | 删除原文件、切片与向量 |
| `GET` / `POST` | `/api/kbs/{kb_id}/conversations` | 对话列表 / 新建对话 |
| `GET` / `PATCH` / `DELETE` | `/api/conversations/{conversation_id}` | 对话详情 / 重命名 / 删除 |
| `GET` | `/api/conversations/{conversation_id}/messages` | 获取持久化消息（含 citations/trace/usage） |
| `POST` | `/api/conversations/{conversation_id}/messages` | **SSE 流式提问**，body：`{"content": "..."}` |
| `POST` | `/api/runs/{run_id}/cancel` | 协作取消当前流式 run |

OpenAPI 文档在 `/api/docs`，OpenAPI JSON 在 `/api/openapi.json`。

命令行体验 SSE：

```bash
# 1) 创建对话
curl -s -X POST http://localhost:8080/api/kbs/<kb_id>/conversations \
  -H "Content-Type: application/json" -d '{}'

# 2) 提问并实时查看事件帧
curl -N -X POST http://localhost:8080/api/conversations/<conversation_id>/messages \
  -H "Content-Type: application/json" \
  -d '{"content":"员工每年有几天带薪年假？"}'
```

## 项目结构

```text
askMydocs/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                  # FastAPI 应用、lifespan、迁移、恢复未完成任务
│  │  ├─ config.py                # pydantic-settings 环境配置
│  │  ├─ database.py / models.py  # async engine、SQLAlchemy ORM
│  │  ├─ schemas.py               # Pydantic 请求/响应模型
│  │  ├─ db/
│  │  │  ├─ migrations.py         # SQL 迁移执行器（advisory lock）
│  │  │  └─ migrations/001_init.sql
│  │  ├─ routers/                 # kbs / documents / conversations / runs / system
│  │  └─ services/
│  │     ├─ document_parser.py    # PDF/DOCX/MD/TXT/HTML 解析
│  │     ├─ chunker.py            # 章节/页面感知重叠切片
│  │     ├─ embeddings.py         # OpenAI 兼容 embeddings + hash 演示实现
│  │     ├─ ingestion.py          # 后台入库任务与重启恢复
│  │     ├─ retrieval.py          # pgvector 单路向量检索
│  │     ├─ llm.py                # 流式 chat completions + mock LLM
│  │     ├─ agent.py              # 手写 Agent 循环 + CitationRegistry
│  │     └─ chat_runtime.py       # SSE 编码、取消、持久化
│  ├─ scripts/smoke_test.py       # 黑盒冒烟脚本
│  ├─ tests/                      # 37 个后端测试（含 3 个真实 pgvector 集成测试）
│  ├─ Dockerfile
│  ├─ pyproject.toml
│  ├─ requirements.txt / requirements-dev.txt
├─ frontend/
│  ├─ src/
│  │  ├─ App.tsx                  # 页面状态、查询与本地持久化恢复
│  │  ├─ api/                     # 类型、fetch 客户端、流式请求
│  │  ├─ hooks/useChatStream.ts   # SSE 状态机、停止、错误与对账
│  │  ├─ lib/sse.ts               # 增量 SSE 解析器（零依赖）
│  │  ├─ components/              # ChatView / MessageBubble / DocumentsView / ...
│  │  └─ styles.css               # 纸感 × 森林绿 × 陶土橙的设计系统
│  ├─ e2e/app.spec.ts             # Playwright 端到端用例
│  ├─ nginx.conf / Dockerfile
│  └─ package.json / vite.config.ts
├─ sample-docs/                   # 示例文档（上传后即可试玩）
├─ scripts/setup.ps1 / dev.ps1    # Windows 本地开发脚本
├─ docs/screenshots/              # README 截图
├─ .github/workflows/ci.yml       # GitHub Actions：后端真实 pgvector 测试 + 前端检查
├─ docker-compose.yml
├─ .env.example
└─ README.md
```

## 测试与验证

项目包含三个层次的自动化测试，另外提供黑盒冒烟脚本：

| 层次 | 内容 | 当前数量 |
| --- | --- | --- |
| 后端单元测试 | 切片边界与重叠、五种文档解析（含最小 PDF）、哈希向量、Agent 循环（tool call、参数错误、搜索异常、重置、去重、步数上限、取消）、SSE 编码、引用注册表 | 34 |
| 后端集成测试（`-m integration`） | 真实 PostgreSQL + pgvector：完整 RAG 流程（上传→入库→检索→SSE→引用→多轮→删除后不可检索）、重复/非法上传、损坏 PDF 失败与重试、重建索引、知识库与对话 CRUD | 3 |
| 前端单元测试 | SSE 增量解析、格式化工具、MarkdownLite 安全渲染（XSS 转义、引用按钮、表格、列表、代码块） | 10 |
| 浏览器端到端测试 | Playwright：新建知识库→上传→流式问答→点击引用→刷新恢复→删除清理；移动端侧栏开合 | 2 |

本机验证到的结果：

- 后端：`37 passed`（使用真实 PostgreSQL 16.2 + pgvector 0.6.2；包含完整 API 与引用链集成测试）。
- 前端：`10 passed`；`npm run lint`、`npm run build` 通过。
- Playwright：`2 passed`（Microsoft Edge，headless；测试脚本也支持未安装 Edge 时的 Chromium）。
- 黑盒冒烟脚本：`SMOKE TEST PASSED`，验证 SSE 事件、引用与数据库持久化一致。

### 复现测试

```powershell
# ── 后端 ──
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 不需要数据库的单元测试
.\.venv\Scripts\python.exe -m pytest -m "not integration" -q

# 集成测试需要一个可用的 PostgreSQL + pgvector，并传入 TEST_DATABASE_URL
$env:TEST_DATABASE_URL = "postgresql+asyncpg://askmydocs:askmydocs@127.0.0.1:5432/askmydocs_test"
.\.venv\Scripts\python.exe -m pytest -q

# Lint 与格式检查
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m ruff format --check app tests scripts

# ── 前端 ──
cd ..\frontend
npm ci --no-audit --no-fund
npm run lint
npm test
npm run build

# ── Playwright（需要先启动完整应用；默认 demo 模式下断言示例问答）──
# 没有安装 Playwright 浏览器时：npx playwright install chromium
# 本机有 Edge 时可用 PLAYWRIGHT_CHANNEL=msedge
$env:E2E_BASE_URL = "http://127.0.0.1:5173"   # 或 Docker 的 http://127.0.0.1:8080
$env:PLAYWRIGHT_CHANNEL = "msedge"
npx playwright test
```

GitHub Actions（`.github/workflows/ci.yml`）会：

- 起一个 `pgvector/pgvector:pg16` service，安装后端依赖，执行 ruff 检查与全部 pytest（包含集成测试）。
- 在 Node 22 下执行前端 `npm ci`、lint、Vitest、生产构建。

> 自动化测试不会请求真实的 LLM / Embedding 外部 API。真实模型的连通性、限流与输出质量取决于你配置的服务商；建议配置完成后运行一次 `backend/scripts/smoke_test.py` 做验证。Docker Compose 与镜像构建配置位于仓库根目录，可在安装 Docker 的机器上直接执行 `docker compose up --build -d`。

## 设计取舍与已知边界

- **为什么只做单路向量检索**：让检索链路可解释、可调试，突出 RAG 主链路与 Agent/SSE 的工程实现。关键词召回、混合检索或 rerank 可以作为后续扩展，但会打破“单路”约束。
- **为什么不使用 Agent 框架**：手写循环能直接控制流式 tool_calls 累积、超时/错误容错、引用编号与取消，不把核心逻辑藏在黑盒里。
- **DEMO 模式的边界**：`HashEmbeddingClient` 是字符 n-gram 哈希，不是语义模型；`MockLLM` 只是摘录式回答。它们用于零密钥体验和自动化测试，不代表真实模型的问答质量。
- **单 worker 假设**：`RUNS` 取消注册表在当前进程内，Docker 的 uvicorn 命令刻意不带 `--workers`。多实例部署需要把运行状态迁移到 Redis 等共享存储。
- **无鉴权**：当前定位是单用户/内网演示与简历项目，没有登录、租户隔离、速率限制和配额。公网部署前请加鉴权、HTTPS、限流，并更换默认数据库密码。
- **PDF 不含 OCR**：扫描版 PDF 没有文本层，会在文档卡片里显示失败原因。
- **引用校验**：提示词明确要求只引用工具返回的 `[n]`，后端只展示回答中实际出现且在 registry 中存在的编号；但不会用另一个 LLM 去逐句判断引用是否“语义蕴含”，这是所有 RAG 系统的共同边界。
- **向量维度固化**：pgvector 的列与 HNSW 索引需要固定维度；换 Embedding 模型时请同时更新 `EMBEDDING_DIM` 并清空旧数据卷重新入库。

## 后续可扩展方向

- 接入 rerank 模型或混合检索（作为可切换的第二阶段，而保留默认单路约束）。
- 文档级权限、用户登录与 API Key 管理；多租户 `workspace_id`。
- 引用段落级高亮、PDF.js 原文定位、对话导出（Markdown / PDF）。
- 把运行注册表、事件缓冲与取消信号迁到 Redis，支持多 worker 与断线重连回放。
- 评估与观测：RAGAS 指标、检索命中率、延迟和 Token 成本看板、Prometheus 指标。

## 简历项目描述参考

可以直接改写到简历“项目经历”中（按实际掌握程度调整）：

> **AskMyDocs · 全栈 RAG 知识库与流式 Agent（个人项目）**
> - 独立设计并实现 React + FastAPI + PostgreSQL/pgvector 全栈知识库：支持多格式文档上传、章节/页码感知切片、OpenAI 兼容 Embedding 批量向量化与 HNSW 余弦索引；实现 SHA-256 去重、后台入库失败重试与重启恢复。
> - 不依赖 LangChain/LlamaIndex，手写流式 tool-calling Agent 循环：累积并执行 `search_knowledge_base` 工具调用、维护单次 run 的引用编号注册表、处理多轮检索与步数上限，并将回答中实际引用的片段及检索轨迹持久化到数据库。
> - 设计 SSE 事件协议（`agent.step`、`tool.*`、`message.delta`、`citations` 等），前端用 fetch + ReadableStream 增量解析；实现协作取消、断线时对已生成内容的后台持久化以及页面刷新后的会话恢复。
> - 工程化交付：JSONB 数据模型与自动 SQL 迁移、pytest 单元 + 真实 PostgreSQL/pgvector 集成测试、Vitest、Playwright、Docker Compose（db/backend/frontend）与 GitHub Actions CI；支持零密钥 DEMO 与真实模型一键切换。

**面试可以展开讲的设计点：**

1. 为什么切分要先按章节/页面分组，再按边界切，而不是固定字符截断？
2. HNSW 索引在带 `kb_id` 过滤时可能召回不足；你如何权衡过滤、阈值与 top-k？（可以继续讨论 pgvector 0.8 的 iterative scan / 分区索引。）
3. Agent 如何累积流式 `tool_calls` 分片？达到最大步数怎么办？工具参数非法或检索异常时怎样不让整条 SSE 崩溃？
4. 引用编号如何保证“工具片段编号 = 最终回答编号”？如何防止模型引用不存在的来源？
5. 客户端断开时为什么需要 shield 的清理路径？如何从单 worker 扩展到多实例？
6. Hash 向量与真实 Embedding 的差异，以及如何评估检索质量？

## 上传到 GitHub

仓库已经准备好提交所需文件（`.gitignore` 会排除 `.env`、虚拟环境、`node_modules`、`data/`、构建产物与测试缓存）：

```powershell
# 在项目根目录（若尚未初始化 Git 仓库）
git init -b main
git add .
git commit -m "feat: AskMyDocs full-stack RAG knowledge base with cited SSE agent"

# 在 GitHub 新建空仓库后
git remote add origin https://github.com/<your-name>/askmydocs.git
git push -u origin main
```

建议的仓库描述：`AskMyDocs：pgvector 单路检索 + 手写流式 Agent + SSE 引用的全栈 RAG 知识库（FastAPI / React / PostgreSQL）`。Topic 可加：`rag`、`pgvector`、`fastapi`、`react`、`sse`、`agent`、`llm`。

## License

[MIT](LICENSE) © 2026 AskMyDocs contributors
