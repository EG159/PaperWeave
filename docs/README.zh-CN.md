# PaperWeave 中文使用说明

[English README](../README.md) · [更新日志](../CHANGELOG.md) · [安全说明](../SECURITY.md)

## 普通用户：只配置一套视觉大模型 API

下载 Releases 中的 `PaperWeave-Windows-portable.zip`，完整解压，双击 `PaperWeave.exe`。
网页会自动打开 http://127.0.0.1:8765。使用期间保持程序窗口开启。

这个 Windows 包包含 Python、依赖、XeLaTeX、所需宏包和 CJK 字体，不需要用户安装 OCR、下载模型或准备显卡。
在“设置”中填写 API 地址、密钥和视觉模型 ID，保存后立即生效。需要使用支持图像输入的模型，纯文本模型不适用。
接口需兼容 `chat/completions`，支持 base64 图像消息。如果服务商不支持 JSON 模式，可在设置中关闭该开关。
“测试视觉 API”会发送一次真实的小型图像请求，按用户自己的服务商规则计费；测试通过不代表论文精度已验证。

更新免安装包前请关闭旧程序，再覆盖解压到原目录，**保留 `data/` 文件夹**，这样可保留密钥、论文与历史记录。

## 从源码运行

预先安装 Python 3.11.8+，推荐 3.12/3.13。Windows 双击 `start.bat`；macOS/Linux 执行 `bash start.sh`。
启动脚本会创建虚拟环境、安装 Python 依赖，并在缺少 XeLaTeX 时自动安装项目内的 TinyTeX。
首次需要联网下载；下载被网络阻断时需要解决连接问题，程序不会伪报安装完成。

VS Code / PyCharm 选用 `.venv` 解释器，工作目录设为根目录，完成首次安装后运行 `run.py`。
也可手动安装 `requirements.txt` 并运行。默认无需编辑 `.env`；高级配置格式见根目录 `.env.example`。
网页设置保存在 `data/preferences.json`，优先于 `.env`。密钥不会返回浏览器或进入分发包。

## 语言

默认自动读取电脑的操作系统界面语言，在设置中可以手动切换，也可恢复“自动”。
中文简体、英文界面内置；其他语言使用用户自己的 API 生成一次，校验完整性后缓存在本机。
尚未配置 API 的非内置语言会明确回退到英文。界面和论文翻译使用相同的 300 多种语言目录，支持输入 BCP-47 语言代码。
阿拉伯语等界面支持从右向左排版。界面语言与论文目标语言互不影响。

## 转换和质量

上传 PDF，选择是否翻译和目标语言，按需添加术语表即可提交。文件中的正文、标题、公式和表格结构均由同一个视觉大模型理解。
程序负责裁切真实图表、检查模型输出、生成 LaTeX 工程、实际编译和打包。
输出保留原论文、LaTeX、实际图片、翻译 PDF、README、逐段原译文及核对报告。

这不是恢复作者原始源码，也不能保证期刊版式逐像素一致。任何模型都不能保证任意论文和所有语言的结果绝对准确。
请重点核对公式、数字、表格、引文、否定关系、专业术语与低资源语言。
译文正文连续排版。**图、表和相邻题注从原 PDF 裁切后保留原文原貌并作为整体浮动排版**，无法定位时附上完整原页并在报告中标注。翻译完成后可点「双栏对照」：左侧原文翻页会定位右侧译文，同一原页的续页可用右栏翻页键阅读。

参考 [Interlinear 的公式保护](https://github.com/Muanyan-mjq/zotero-interlinear/blob/0c91cfe60faeecb0f557c556a71bb25acea67e17/src/translationFormat.ts) 和 [分段处理](https://github.com/Muanyan-mjq/zotero-interlinear/blob/0c91cfe60faeecb0f557c556a71bb25acea67e17/src/translationPipeline.ts)，翻译和审校前会保护公式、代码与链接。每段译文必须完整归还占位符。返回格式错误时会缩小批次；仍有失败的段落会保留原文或可用草稿，任务状态和审校记录会标明对应位置；重新处理时可复用通过审校的缓存。

## GitHub 分发

根目录 README 有完整构建命令。源码和运行时分开分发：源码可以直接进 Git 仓库；
`PaperWeave-Windows-portable.zip` 作为 Release 附件上传。不要提交 `.env`、`data/`、`runtimes/`、`build/`、`dist/` 或构建环境。
代码许可证见 [LICENSE](../LICENSE)，第三方组件保留各自许可证，打包时应保留它们（见 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)）。

更多版本变更记录见 [CHANGELOG.md](../CHANGELOG.md)。
