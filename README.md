# AssetMaker

可实际操作的本地 3D 模块生产工作台：参数编辑 → Blender 生成 → GLB 验收 → Godot 导入与物理验收 → 项目包交付。

## 启动

已配置依赖后，双击仓库根目录的 **start.cmd**，打开 <http://127.0.0.1:8787>。关闭服务终端或按 Ctrl+C 可停止服务；记录和产物保留在本机。

首次安装（Python 3.11+、Node.js 22、Blender 5.2、Godot 4.x）：

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
npm.cmd ci --cache .npm-cache
npm.cmd run build
.\start.cmd
~~~

应用默认检测本机的 Blender 5.2 和 Godot。其他安装位置可复制 assetmaker.local.example.json 为 assetmaker.local.json 后修改路径，也可设置 ASSETMAKER_BLENDER、ASSETMAKER_GODOT 环境变量。修改后可在界面的“运行环境”重新检测。

## 实际操作

1. 选择直墙、窗洞墙、门洞墙、转角墙、楼板或楼梯。
2. 调整尺寸、材质、三角形预算。参数草稿即时预览；草稿与已有任务不同会明确提示。
3. 点击“构建并导入 Godot”。单个后台工作进程按顺序运行本机 Blender 与 Godot。
4. 在“构建流程”查看真实状态、耗时和工具日志，可取消任务。失败会阻止后续步骤。
5. 验收通过后，视图加载实际 Blender GLB；可查看连接点、碰撞体、线框及两个模块的连接点拼装。
6. 下载 GLB、Blender 源文件、验收报告或 Godot 项目包。“在 Godot 打开”会启动该任务的独立验收项目，“运行预览”启动可旋转、缩放的 Godot 预览窗口。

同样规格默认复用现有任务或已通过产物；需要重建时勾选“强制重新构建”。重试会从头创建新任务并保留旧记录。工具或生成器升级后应强制重建。

本版使用固定六步生产流程；自由节点编辑、AI 生成、跨任务共用材质库、导航烘焙和直接写入现有游戏项目尚未实现。每个任务使用独立 Godot 项目，不修改当前打开的游戏或 Blender 场景。

## 资产契约与验收

- 逻辑坐标：米、Y 轴向上，模块原点位于地面中心。楼板顶面 Y=0。
- 模块跨度：2–8 m，0.5 m 网格；开口两侧至少保留 0.20 m，门洞净宽至少 0.90 m。
- 楼梯宽 1.4 m；踏步数按单级高度不超过 0.18 m 计算，水平踏面至少 0.24 m。
- 砖墙、木板和混凝土纹理由程序生成，按 2 m 世界尺度映射，无外部材质下载。
- Blender 输出硬表面网格、UV、PBR 材质、实际连接点 Empty、GLB 和 .blend。
- Python 独立读取 GLB 二进制，检查坐标、尺寸、三角形、退化面、UV、法线、连接点和实际网格开口。
- Godot 保存并重载 .tscn，检查导入尺度、材质、Marker3D、碰撞射线、楼板顶面和楼梯起止高度。
- 通过后输出 .tscn、外部 .tres 材质、MeshLibrary 与可独立打开的 Godot 项目包。

以上为结构和技术验收，外观与艺术风格仍需人工在 3D 视图检查。当前纹理主要表达材质类别，没有法线贴图或高模细节烘焙。

## 文件与命令

~~~text
assetmaker/          API、任务、SQLite、规格与 GLB 验收
workers/             后台 Blender 生成脚本
godot_template/      独立 Godot 验收项目与构建脚本
frontend/            React + Three.js 实际操作界面
presets/             JSON 规格样例
tests/               规格/API 测试与真实 Blender/Godot 集成测试
data/jobs/<任务ID>/   每个任务的产物、报告、日志、Godot 项目和 ZIP
~~~

命令行构建（停止同一数据目录的服务后执行）：

~~~powershell
.\.venv\Scripts\python.exe -m assetmaker build presets/door.json --force
~~~

开发模式：一个终端运行 python -m assetmaker serve，另一个运行 npm.cmd run dev，打开 Vite 地址。生产界面由 Python 服务直接提供，无需 Node.js 常驻。

检查：

~~~powershell
npm.cmd run build
.\.venv\Scripts\python.exe -m pytest -q --basetemp data/pytest-run
~~~

集成测试实际启动 Blender/Godot，并覆盖六种模块、过低预算阻断、损坏 GLB 连接点及运行中取消。缺少工具时集成部分会跳过。生产数据库与测试数据相互独立。

服务仅监听 127.0.0.1，单工作进程运行。相同数据目录有进程锁保护；服务重启后，未开始的任务继续排队，中断的任务标为失败供手动重试。可设置 ASSETMAKER_DATA 更改数据目录。
