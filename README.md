#CareerMatch AI - AI求职匹配助手

CareerMatch AI是一个本地运行的AI求职辅助Web应用，用于管理简历资料、导入岗位JD、分析岗位匹配度、生成打招呼话术，并跟踪投递状态。模型服务不可用时，系统会自动使用本地规则评分，保证核心流程仍可使用。

## 功能特性

- 管理简历基础信息、技能栈和项目经历
- 手动添加或批量导入岗位JD
- 通过浏览器扩展导入BOSS直聘当前页面可见岗位
- 将岗位加入待匹配队列并批量分析
- 调用DeepSeek兼容接口进行AI匹配评分
- 模型不可用时使用本地规则兜底评分
- 根据岗位和简历生成打招呼话术
- 管理岗位列表、投递记录和跟进状态

## 环境要求

- Python 3.10+
- DeepSeek或其他OpenAI兼容接口的API Key

## 快速启动

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

启动后访问：

```text
http://127.0.0.1:8000
```

使用模型功能前，请先编辑`.env`：

```text
DEEPSEEK_API_KEY=your_deepseek_api_key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-pro
DATABASE_URL=sqlite:///./data/app.db
```

SQLite 数据库会在应用启动时自动创建到`data/`目录。`.env`本地数据库、日志、虚拟环境、浏览器缓存和临时文件默认不会提交到 Git。

## 浏览器扩展

扩展源码位于`browser-extension/`。

使用方式：

1. 打开Chrome或Edge的扩展管理页面。
2. 开启“开发者模式”。
3. 点击“加载已解压的扩展程序”。
4. 选择项目中的`browser-extension`目录。
5. 打开BOSS直聘岗位列表页或岗位详情页。
6. 点击扩展按钮，将当前页面可见岗位导入本地系统。

扩展只读取当前浏览器页面中已经可见的内容，不绕过登录、验证码或平台风控。

## Docker启动

```powershell
cd docker
docker compose up --build
```

启动容器前，请确认项目根目录已经存在配置好的`.env`文件。

## 开发说明

- 运行数据保存在`data/`。
- 浏览器自动化临时输出保存在`tmp/`。
- 本地密钥只放在`.env`，仓库中只提交`.env.example`。
- `check_db.py`和`check_db2.py`是可选的本地数据库检查脚本。
