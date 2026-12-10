# 预写重放台（cc-walrepro-lab）

系统与存储 · 预写日志崩溃重放。主链是库实例、WAL 段、检查点、撕裂页、崩溃重放、复原校验、升正放行。

## 登录

- 地址：http://127.0.0.1:15200/login
- 值班写口：admin / admin123
- 只读观察：observer / admin123

## 页面

库实例册 → WAL段装载 → 检查点钉 → 撕裂页探测 → 崩溃重放 → 复原校验 → 升正放行

右侧琥珀抽屉切换七个页面，不是左侧轨，也不是底栏。

## 试档

`backend/fixtures` 里有一致段、撕裂页、截断段、校验坏、日志号缺口、检查点越界和错误段头标记。段标记是 `WAL1`。

## 本地

```powershell
cd backend
$env:PYTHONPATH = (Get-Location).Path
$env:WALREPRO_DATA = "$pwd\..\data"
python -m pytest ..\tests -q
```

## 容器

```powershell
docker compose up -d --build
```

端口 15200。技术栈是 Starlette + Uvicorn，多 HTML 真翻页，SQLite。
