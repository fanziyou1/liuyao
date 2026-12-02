# 六爻占卜 Web 应用

单机可部署的六爻占卜应用：摇卦/手动起卦 → 传统六爻排盘（64卦、纳甲、六亲、世应、六神、变卦）→ AI 结构化解读（超时/重试/降级兜底）→ SQLite 历史存档。支持**用户注册/登录**，历史卦例按用户隔离。

## 技术栈

- Python 3.11+ / FastAPI / SQLAlchemy 2.0 / SQLite
- Jinja2 服务端渲染 + 原生 JS（无前端构建链）
- httpx 直连 OpenAI 兼容 `/chat/completions`（AI 解读）
- 登录会话：PBKDF2-SHA256 密码哈希 + HMAC-SHA256 签名 Cookie（标准库实现，零额外依赖）

## 快速启动

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置环境变量（可选，不配则 AI 解读自动降级为规则引擎）
copy .env.example .env   # Windows
# 编辑 .env 填入 LLM_API_KEY；生产环境务必设置 SESSION_SECRET

# 3. 启动
python run.py
# 或: uvicorn app.main:app --host 127.0.0.1 --port 8000
```

访问 http://127.0.0.1:8000 —— 首次使用先注册账号（注册即自动登录）。

> **数据位置**：SQLite 默认锚定项目根目录的 `liuyao.db`（绝对路径），从任意工作目录启动均读写同一份数据；如需自定义可设置 `DATABASE_URL`（注意相对路径会随启动目录漂移）。

## 登录功能说明

- `POST /api/auth/register` 注册并自动登录（201）；`POST /api/auth/login` 登录；`POST /api/auth/logout` 登出（服务端吊销 Token）；`GET /api/auth/me` 当前用户
- 未登录：页面重定向 `/login`，API 返回 401
- 历史卦例按用户隔离：用户 A 无法查看/解读用户 B 的卦例（列表、详情、解读端点均校验归属）
- 密码不落明文（PBKDF2-SHA256，10 万轮迭代 + 随机盐）；会话 Cookie HttpOnly + SameSite=Lax
- **首个注册的用户（id=1）自动接管升级前的存量卦例**

## 测试

```bash
pytest --cov=app --cov-report=term-missing
```

覆盖率阈值 80%（当前约 96.8%，960 个用例，全量回归约 7 秒）。测试基座已隔离本地 `.env`（清空 LLM Key、固定会话密钥），使用内存 SQLite 与 FakeLLM，保证离线可复现。

## 项目结构

```
app/
├── main.py            # create_app() 工厂 + lifespan 建表
├── config.py          # pydantic-settings 配置
├── models/            # Pydantic 领域模型 + SQLAlchemy ORM
├── algorithms/        # 纯函数排盘算法（零 IO，全部可注入参数）
├── services/          # 业务编排 + AI 解读（超时/重试/降级状态机）
├── db/                # engine/session + Repository
├── routes/            # REST API + Jinja2 页面路由
├── templates/         # Jinja2 模板
└── static/            # CSS / JS
tests/                 # pytest 测试（内存库 + FakeLLM 注入）
```

## 依赖方向（铁律）

```
routes → services → { algorithms, models, db }
db → models
algorithms → models（仅类型，不 import services/db/routes）
```
