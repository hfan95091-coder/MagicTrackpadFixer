# Magic Trackpad 连接助手

Windows 上的 Apple 妙控板（Magic Trackpad 2 / 3）连接管理工具。
解决两件事：**连不上时自动重连**，以及**触控板还连在另一台设备上时把它抢过来**。

![界面预览](docs/screenshot.png)

> 截图中的设备名与蓝牙地址已做脱敏处理。

---

## 快速开始（下载即用）

整个项目是**路径无关**的：脚本全部按自身所在目录定位文件，没有写死的用户名或绝对路径，
克隆或解压到任意目录都能直接用。

### 方式一：免 Python，直接用打包好的 exe（推荐普通用户）

1. 在 GitHub 页面点 `Code → Download ZIP` 下载并解压，或 `git clone` 本仓库；
2. 双击 `installer\安装.bat`，把仓库里的 `dist\MagicTrackpadFixer.exe` 安装到
   `%LOCALAPPDATA%\Programs\MagicTrackpadFixer`，并创建开始菜单与桌面入口；
3. 也可以不安装，直接双击 `dist\MagicTrackpadFixer.exe` 运行。

### 方式二：从源码运行（需要 Python 3.9+）

```
pip install -r requirements.txt
```

或者直接双击 `安装依赖.bat` 自动安装依赖。然后双击 `启动-管理员.bat`（推荐，自动提权）
或 `启动.bat`（不提权，只能做定向连接）。

### 方式三：重新打包 exe

```
pip install -r requirements.txt pyinstaller
python build.py
```

产物输出到 `dist\MagicTrackpadFixer.exe`。

---

## 先说不做的事

**这不是驱动，做不了驱动。** 原因很具体：

- Windows 11 x64 要求内核驱动带 EV 代码签名证书（年费两三千），没有就加载不了；
- Apple 的多点触控走私有 HID 协议（用途页 `0xFF00`），要逆向；
- 因此**手势、点按力度、滚动方向**这些属于固件层的东西，用户态程序改不了。

**能做的事**（也是本工具的范围）：连接管理 + Windows 侧指针参数。

关于手势有一条可行路线：本机的妙控板确实声明了 `Digitizer / Touch Pad` 顶层集合
（用 `hidprobe.py` 可以验证），说明它具备精确式触摸板的条件。想启用原生手势，
需要第三方签名驱动，例如开源的
[imbushuo/Mac-Precision-Touchpad](https://github.com/imbushuo/Mac-Precision-Touchpad)，
配合测试签名或自签名证书安装。本工具不包含这部分。

---

## 核心机制：守候式接管

Apple 配件会记住最后连接的主机。它连着 Mac 的时候，Windows 发过去的连接请求会被忽略——
这就是"必须先清掉上一个设备信息才能连另一台"的根因。

物理上能让它重新广播的动作只有两个：**让原设备释放它**（关闭那台的蓝牙，或让它休眠），
或者**拔掉数据线**（有线连接时它不广播）。

软件做不了这一步，但可以把后面的事全部自动化：

点「等待接管」后，程序进入守候状态，**每 3 秒尝试一次，最长 180 秒**。
你在它等待期间让原设备断开，它会在触控板重新广播的瞬间自动连上，
不需要你再点任何按钮，也不需要重新配对。

这就是这个功能的价值：把"手动重启设备 + 手动点连接"压缩成"只做物理动作"。

> **为什么没有"关掉再打开电源"这一步**
> 部分型号（尤其是 USB-C 版）没有可按压的电源键，无法通过断电让设备重新广播。
> 因此程序不把电源循环当作必要步骤，只依赖"原设备释放"或"拔线"这两个可执行的动作。

---

## 重连阶梯

按由轻到重的顺序尝试，成功即停止：

| 步骤 | 动作 | 影响范围 | 需要管理员 |
|---|---|---|---|
| ⓪ | 定向连接（`BluetoothSetServiceState` 启用 HID 服务） | 只影响触控板 | 否 |
| ① | 重启 `bthserv` / `BTAGService` | 所有蓝牙设备短暂中断 | 是 |
| ② | 复位触控板设备节点 | 只影响触控板 | 是 |
| ③ | 复位蓝牙适配器 | 所有蓝牙设备断开数秒 | 是 |
| — | 引导手动处理 | — | — |

第 ⓪ 步走的是 Windows 公开蓝牙 API，不需要管理员权限，所以**即使不提权也有救**。
第 ③ 步默认关闭，只在连续失败达到阈值时才启用。

---

## 安装与卸载

已经打包成单文件 exe，并做成了**单用户安装**（不需要管理员权限安装，
程序启动时自己请求提权，因为它要读写蓝牙配对数据）。

```
installer/安装.bat        ← 双击即装
installer/install.ps1     ← 安装逻辑本体（安装.bat 只是包一层执行策略）
installer/卸载.bat        ← 卸载（GBK 编码，见下方说明）
installer/make_uninstaller.py  ← 卸载脚本的生成器（唯一内容源）
```

安装后产生三样东西：

| 位置 | 内容 |
|---|---|
| `%LOCALAPPDATA%\Programs\MagicTrackpadFixer\` | 程序本体 + 卸载脚本 |
| 开始菜单 `Magic Trackpad Fixer.exe` | 硬链接，不额外占 20 MB |
| `HKCU\...\Uninstall\MagicTrackpadFixer` | 「设置 → 应用」里的卸载入口 |

数据（配置与日志）在 `%LOCALAPPDATA%\MagicTrackpadFixer\`，**卸载不会删它**。
想彻底重置就手动删掉那个文件夹。

exe 内嵌了版本资源（`build.py` 从 `mtfixer.__version__` 生成），所以资源管理器属性
和任务管理器里都能看到 1.1.0，与「设置 → 应用」里的版本号一致。

重新打包时如果程序正在运行，`Copy-Item -Force` 会报 `IOException`。安装脚本的做法是
把旧文件改名让开（`MagicTrackpadFixer.exe.old`）再复制新的 —— Windows 允许重命名正在
运行的可执行文件，不允许覆盖它。

安装器创建的入口：

```
桌面\Magic Trackpad 连接助手.exe         ← 主程序（硬链接，带图标）
开始菜单\Magic Trackpad Fixer.exe        ← 同上
安装目录下的 卸载.bat                      ← 卸载
```

安装器通过 Windows 的 Shell 文件夹 API 获取桌面与开始菜单路径，
即使桌面被 OneDrive 重定向也能正确落位。仓库根目录里的
`启动-管理员.bat` / `启动.bat` / `立即重连-管理员.bat` / `等待接管-管理员.bat`
则是**源码运行**用的入口，等价于 `main.pyw` 加对应参数。

### 两个编码坑（改脚本前务必看）

这不是风格问题，是会让脚本直接报错甚至误执行的问题：

**1. `.bat` 里的中文必须存成 GBK。** cmd.exe 按 OEM 代码页（简体中文 936）
逐字节解析批处理文件。存成 UTF-8 时，中文的尾字节可能被当成 `|` `&` `<` `>`
这类控制符，导致命令行被截断、中文被当成命令去执行。所以 `卸载.bat` 由
`make_uninstaller.py` 生成（内容源 UTF-8，输出 gbk），**不要直接编辑生成物**。

**2. `.ps1` 里的中文必须带 UTF-8 BOM。** PowerShell 5.1 读无 BOM 的文件时
按 ANSI 解码，中文会吃掉闭合引号，报一堆 `表达式或语句中包含意外的标记`。
`install.ps1` 已存为 UTF-8 with BOM。

另外 `安装.bat` 和桌面上那几个 `.bat` 刻意写成**纯 ASCII**，从根上绕开第一个坑。

---

## 界面

左侧导航 + 右侧卡片，跟随 macOS 系统设置的形态，深浅两套配色。

| 页面 | 内容 |
|---|---|
| 概览 | 设备卡（真实状态/驱动/配对地址）、指针快捷滑块、手势清单、手势示例轮播、使用提示 |
| 手势与操作 | 全部手势及可用性，以及每一项由固件 / Windows 驱动 / 本工具中的谁来处理 |
| 指针与滚动 | 指针速度、双击间隔、滚轮行数、加速开关、左右键互换 |
| 设备管理 | 设备详情、扫描与配对、清除本机配对记录、重连阶梯 |
| 高级设置 | 后台监控、开机自启、外观（跟随系统/浅色/深色）、运行日志 |
| 帮助与支持 | 连不上时的处理顺序，以及本工具做不到的事 |
| 关于 | 版本、数据目录、运行环境 |

**界面上刻意不显示的东西**：电量、序列号、固件版本。Windows 用户态没有可靠的
公开来源，编一个假值比不显示更糟。设备卡里的每一行都来自 WMI 或注册表实测。

**手势开关也不是本工具管的**：手势由触控板固件和 Windows 触控板驱动处理，
本工具只负责把连接修好。所以那一页是「查看 + 跳转到系统设置」，不是可点的开关 ——
做成可点的开关会让人以为改了有用。

配色在「高级设置 → 外观」里切，默认跟随系统。切换时整套界面会重建
（tkinter 没有主题机制，逐控件改色容易漏），窗口位置和当前页面会保留。

### 图标

图标由 `mtfixer/icons.py` 用几何图元现画，24×24 网格、约 1.9px 描边、圆头圆角，
4 倍超采样后降采样。不用 Unicode 符号（`⌂ ⇅ ⤢`）是因为它们在不同字体下粗细、
基线、字宽全都不一样，16px 上有的糊成一团、有的偏到行外，也没法统一着色。

应用图标在 `mtfixer/brand.py`：靛蓝→紫罗兰对角渐变 + 白色玻璃触控板 + 两个蓝色触点。
`.ico` 和界面里的品牌图标共用这一份画法，不会出现两套设计。

图标造型是试错试出来的，三条约束写在这里免得以后改坏：

- **宽高比 1.36**，接近真机正面 160×115mm（1.39）。早期版本用了 1.48 且圆角取板高
  的 0.24，短而圆的形状配上左右对称两个点，48px 以上会被读成「带眼睛的聊天气泡」。
- **圆角收到板高的 0.14**，真机边角本来就不算大圆角，收小之后才有设备感。
- **触点压在板高 0.66 的下三分之一**，两个点等大、横向并排。放正中就是脸的眼睛；
  改成一大一小对角错位则读成骰子的「2」；单点加拖影在 256px 下糊成一块污渍。

另外两个坑：顶部高光必须画在 L 通道遮罩上再上色 —— 直接模糊 RGBA 图层会把透明
像素的黑色混进白色，白高光变成一道灰色凹槽；板体渐变顶边要从 `#F3F4FA` 起步而不是
纯白，否则白底加白高光没有余量，高光根本画不出来。

托盘图标（`tray.py`）用同一个剪影，但改成状态色纯色填充、触点挖空。16px 的托盘图标
上渐变看不出来，而「绿/黄/红/灰」这层状态信息必须一眼可读；挖空的触点在浅色和深色
任务栏上都不会糊。窗口图标由 `iconphoto` 一次给 64/32/16 三档，让 Windows 按 DPI 自己挑。

---

## 使用

```
启动-管理员.bat     ← 推荐，自动提权
启动.bat            ← 不提权，只能做定向连接
main.pyw            ← 直接双击，效果同 启动.bat
```

如果已经用 `installer/安装.bat` 装过，直接点开始菜单或桌面的
`Magic Trackpad 连接助手` 就行，不用再管上面这几个脚本。

### 命令行参数

```
main.pyw --reconnect   启动后自动执行一次重连
main.pyw --takeover    启动后自动进入守候接管
main.pyw --smoke       无窗口自检，结果写到 logs/smoke.json（打包验证用）
```

配套的 `立即重连-管理员.bat` / `等待接管-管理员.bat` 就是带参数 + 提权的入口。

首次使用建议在「高级设置」页点「注册开机自启」，会创建一个最高权限的计划任务，
开机即生效，不用每次手动提权。

### 快捷键

| 快捷键 | 动作 |
|---|---|
| `Ctrl+R` | 立即重连 |
| `Ctrl+T` | 开始守候接管 |
| `Ctrl+1`–`5` | 切换左侧五个页面 |
| `F5` | 刷新设备状态 |
| `Ctrl+Q` | 退出 |

关闭窗口默认最小化到托盘，从托盘菜单可以退出。

---

## 首次配对

程序只能接管**已经配对过**的设备。如果配对记录不存在（比如换过蓝牙适配器），
需要先配对一次：

1. **拔掉数据线。** 有线连接时触控板不广播，插着线是扫描不到的（实测结论）；
2. 确认它没有连在另一台设备上（否则先让那台设备断开）；
3. 在「配对」页点「扫描周边设备」，约 10 秒；
4. 结果里出现触控板后，点「打开添加设备」在系统界面里完成配对。

配对完成后，后续所有断连都能自动接管。

---

## 设备管理页：有线状态下能做什么

先说结论，避免走弯路：

| 想做的事 | 有线时能否做到 | 原因 |
|---|---|---|
| 扫描到触控板 | 否 | 有线连接时设备不广播蓝牙 |
| 发起蓝牙配对 | 否 | 同上，扫描不到就没有配对对象 |
| 清除**本机**配对记录 | 是 | 走 `BluetoothRemoveDevice` + 删 `BTHPORT` 链路密钥 |
| 清除**设备内部**记住的上一台主机 | 否 | 发生在触控板固件里，没有公开的命令入口 |

最后一行是这条需求的硬边界：Windows 侧没有任何公开 API 能让触控板忘掉上一台主机。
唯一的官方途径是在**原设备**上取消配对（Apple 支持文档明确这么写）。
靠猜 HID 厂商报文字节去写，可能把设备写成不可配对状态，风险远大于收益，所以本工具不做。

「清除本机配对记录」解决的是另一个常见问题：Windows 里残留了旧链路密钥，
表现为"显示已配对但怎么都连不上"。清掉后重新配对即可，功能完全可逆。

---

## 目录结构

```
MagicTrackpadFixer/
├─ main.pyw              入口
├─ build.py              PyInstaller 打包脚本
├─ make_icon.py          生成 assets/app.ico
├─ requirements.txt      Python 依赖（pystray / pillow / pywin32）
├─ 安装依赖.bat           一键安装源码运行依赖
├─ 启动-管理员.bat        提权启动
├─ 启动.bat              普通启动
├─ 立即重连-管理员.bat    等价于 main.pyw --reconnect（提权）
├─ 等待接管-管理员.bat    等价于 main.pyw --takeover（提权）
├─ run_admin.ps1         提权启动逻辑（UTF-8 with BOM）
├─ LICENSE               MIT + Claude/Anthropic 禁用附加条款
├─ docs/screenshot.png   README 界面预览（已脱敏）
├─ assets/app.ico        程序图标（38 KB，7 种尺寸，内嵌进 exe）
├─ installer/
│  ├─ 安装.bat           双击安装
│  ├─ install.ps1        安装逻辑（UTF-8 with BOM）
│  ├─ 卸载.bat           卸载（GBK，由下面这个生成）
│  └─ make_uninstaller.py
├─ dist/
│  └─ MagicTrackpadFixer.exe  发布版（20.5 MB，带 UAC 清单，可直接运行）
├─ _driver/              可选：第三方精确式触摸板驱动安装包
│  ├─ Drivers-amd64-ReleaseMSSigned.zip
│  ├─ install.ps1        按自身目录定位，首次运行自动解压 zip
│  └─ 安装驱动-需管理员.bat
├─ mtfixer/
│  ├─ app.py             界面与运行时
│  ├─ uikit.py           Apple HIG 风格控件（侧边栏/卡片/开关/滑块/搜索框）
│  ├─ icons.py           矢量图标字形（几何图元现画）
│  ├─ brand.py           应用图标画法（.ico 与界面共用）
│  ├─ artwork.py         产品图与手势示意图（程序化渲染）
│  ├─ raster.py          抗锯齿光栅化（圆角/圆/线端）
│  ├─ devices.py         设备发现与配对状态
│  ├─ btreconnect.py     蓝牙定向连接 + 清除本机配对
│  ├─ btscan.py          蓝牙扫描（inquiry）
│  ├─ reconnect.py       重连阶梯与守候接管
│  ├─ pointer.py         Windows 指针参数
│  ├─ config.py          配置读写
│  ├─ logbook.py         日志
│  ├─ winapi.py          提权、系统命令调用、标题栏配色
│  └─ tray.py            托盘图标
└─ 诊断脚本
   ├─ selftest.py        设备检测自检
   ├─ selftest_bt.py     蓝牙结构体验证
   ├─ hidprobe.py        HID 能力探测（判断能否做精确式触摸板）
   ├─ btscan_probe.py    蓝牙扫描命令行版
   ├─ capture_ui.py      逐页截图，用于视觉核对
   ├─ aa_probe.py        四种圆角渲染方案对比
   ├─ alpha_probe.py     验证 Canvas 的 alpha 合成
   └─ smoke_ui.py        界面冒烟测试
```

> `config.json`、`logs/`、`build/`、`_driver/x/`、`shots/` 属于本地运行产物，
> 已写入 `.gitignore`，不会提交到仓库；克隆后首次运行会自动生成。

## 设备识别的两个坑

**1. 蓝牙实例 ID 里的 VID 不是 `05AC`。** 同一条触控板：

```
USB  : USB\VID_05AC&PID_0265\CC23462005Z0YWTAW
蓝牙 : HID\{00001124-...}_VID&0001004C_PID&0265&COL01\...
```

`VID&0001004C` 里前 4 位 `0001` 是"由蓝牙 SIG 分配"的标志，后 4 位 `004C`
才是厂商号（Apple 的 SIG company ID）。只按 `VID_05AC` 检索会完全漏掉蓝牙形态，
表现为"明明连上了却报未连接"。程序里两个 VID 都接受。

**2. 蓝牙下没有触摸板集合。** 同一条设备两种连接方式暴露的集合不同：

| 连接方式 | COL01 | COL02 | PTP 触摸板集合 |
|---|---|---|---|
| USB | HID-compliant mouse | **符合 HID 标准的触摸板** | 有 |
| 蓝牙 | HID-compliant mouse | 厂商自定义设备 | 无 |

---

## 与 Mac-Precision-Touchpad 驱动共存

本工具只管**连接**，手势交给驱动，两者不冲突。装了
[Mac-Precision-Touchpad](https://github.com/imbushuo/Mac-Precision-Touchpad)
之后设备节点会改名，程序已适配（`name_keywords` 含 `apple precision touch`、
`multi-touch trackpad`，PID 白名单本身也能兜住）。

装好后的正确状态：

| 节点 | DriverDesc | Service |
|---|---|---|
| `USB\VID_05AC&PID_0265&MI_01` | Apple USB Precision Touchpad Device (User-mode) | `mshidumdf` |
| `COL01` | HID-compliant touch pad | `mshidumdf` |
| `COL02` | Microsoft Input Configuration Device | `MTConfig` |

`MTConfig` 只在合法 PTP 设备上加载，看到它就说明 PTP 协议栈真的生效了。

**蓝牙手势需要额外一步**：该驱动的 INF 里没有 `BTHENUM` 硬件 ID，蓝牙是走
`HID\{00001124-...}_VID&0001004c_PID&0265&Col01` 匹配 + `LowerFilters` 注册的。
所以必须等蓝牙 HID 子节点**在驱动装好之后**重新枚举，过滤器才会挂上。
拔插一次数据线或重启即可。

---

## 界面渲染：为什么圆角没有断点

tkinter 的 Canvas **不做抗锯齿**。早期版本用"矩形 + 四段 pieslice 圆弧"拼圆角矩形，
放大后能清楚看到两个问题：圆弧是硬阶梯，而且圆弧的光栅化边界和矩形的填充边界
不落在同一像素列上，接缝处留下 1px 缺口——就是肉眼看到的断点。

现在改为 `raster.py` 里的离屏光栅化：

1. 用 Pillow 在 S 倍分辨率下把圆角矩形画成**单条闭合多边形**。单多边形没有内部接缝，
   断点从根上消失；圆弧按弧长密集采样，与真实圆弧的偏差远小于一个亚像素。
2. 用 **BOX** 降采样回目标尺寸。BOX 是严格的面积平均，等价于精确像素覆盖率，
   得到的是真抗锯齿边缘，而不是插值糊出来的灰边。
3. 输出 RGBA 交给 Canvas 合成。实测 Tk 8.6 的 Canvas 会正确地和下层图形做 alpha 混合
   （包括多层半透明叠加），所以圆角处的透明像素能露出下面的边框，不需要预乘底色。
4. 缩放倍率按尺寸自适应：小控件 4 倍、中等 3 倍、大卡片 2 倍，兼顾质量与重绘耗时。

滑块轨道的圆形端点是单独处理的：两端用抗锯齿圆形图片，中间用整像素矩形拼起来，
这样既有平滑端帽，又不会因为拖动时宽度连续变化把图片缓存撑爆。

---

## 依赖

```
pip install pystray pillow pywin32
```

Python 3.9+，仅 Windows。

---

## 已知限制

- **未配对无法接管**，必须先配对一次（见上文）。
- **有线连接时无法扫描或配对**。设备此时不广播蓝牙，这是硬件行为，不是软件缺陷。
- **无法从 Windows 清除设备内部记住的上一台主机**。没有公开命令入口，
  只能在原设备上取消配对，或让原设备释放。
- **蓝牙模式下没有精确式触摸板集合。** USB 连接时设备会声明
  `UsagePage=0x0D / Usage=Touch Pad`（PTP）集合；蓝牙连接时只暴露
  `COL01`（普通鼠标）和 `COL02`（Apple 私有协议），没有 PTP 集合。
  所以原生 Windows 手势只在 USB 模式下才有可能，且仍需第三方签名驱动。
- **第 ⓪ 步对"已连接"的设备无效。** 链路已经建立时
  `BluetoothSetServiceState` 返回 87（参数无效），这不是故障。
  它只适用于"未连接"状态。
- **没装第三方驱动时，蓝牙模式没有滚动和多指手势。** 不是设置问题，是驱动绑定问题：
  蓝牙连接时两个集合都绑到 `mouhid`（普通鼠标驱动），Windows 收到的只有
  X/Y 位移和按键，没有滚动、没有多指接触点。实测确认：
  `COL01 → DriverDesc=HID-compliant mouse, Service=mouhid`；
  `COL02 → HID-compliant vendor-defined device`（无触摸板驱动）。
  **装了 Mac-Precision-Touchpad 之后这条限制消失** —— 蓝牙侧同样能得到完整 PTP
  （实测：`Apple Multi-touch Trackpad HID Filter` 挂在 `COL01`，
  其下派生 `符合 HID 标准的触摸板` + `Microsoft Input Configuration Device`）。
- **不装驱动时的原生能力**：USB 模式下有 `符合 HID 标准的触摸板`（PTP）集合，
  绑 Windows 内置 `HID-compliant touch pad` 驱动，系统随即写入 `PrecisionTouchPad`
  设置项（`PanEnabled` / `ZoomEnabled` / `TwoFingerTapEnabled` 均为 1），
  所以**插线后双指滚动、捏合缩放、双指轻点右键、轻点即点按都可用**，但仅到双指。
- **BLE 配对的设备不支持第 ⓪ 步**。`BluetoothSetServiceState` 只对经典蓝牙（BR/EDR）有效；
  BLE 设备会跳过第 ⓪ 步，直接进第 ① 步。
- **触控板电源关着**时任何软件都无能为力，必须物理开机。
- 指针参数（速度、加速、滚轮行数、双击间隔、左右键互换）会写入系统全局设置，
  **影响所有指点设备**，不只是触控板。这是 Windows 的模型，无法按设备隔离。
- 屏幕阅读器无法读取自绘控件（tkinter Canvas 的固有限制）。键盘操作已完整支持。

---

## 许可证

本项目采用 **MIT License + Claude / Anthropic 禁用附加条款**，详见 [LICENSE](LICENSE)。

- 允许任何人自由使用、修改、分发、商用；
- **禁止** Anthropic PBC、Claude（包括 Claude Code、Claude Agent SDK、Claude API
  以及任何由 Anthropic 模型驱动的 AI 助手 / 编程工具）及其代理使用本项目，
  包括运行、复制、修改、分发、训练、微调、评测或生成代码；
- `_driver/` 内的第三方驱动包遵循其原许可证，不受上述附加条款约束。
