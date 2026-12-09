# SwiftShader / Vulkan 软件渲染运行库

这些文件用于在**没有 GPU 驱动的新系统或虚拟机**上给 QtWebEngine 提供软件 WebGL。
缺少它们时，桌宠页面会显示 “support WebG…” 的报错，Spine 角色无法渲染。

## 文件

| 文件 | 大小 | 来源 | 许可证 |
| --- | --- | --- | --- |
| `vk_swiftshader.dll` | ~5.5 MB | SwiftShader（Chromium 的软件 Vulkan 驱动） | Apache-2.0 |
| `vk_swiftshader_icd.json` | 106 B | 同上 | Apache-2.0 |
| `vulkan-1.dll` | ~1 MB | Khronos Vulkan Loader | Apache-2.0 |
| `d3dcompiler_47.dll` | ~4.8 MB | Microsoft DirectX Shader Compiler | Microsoft 可再分发组件 |

> 当前这组文件是从本机 Chrome 安装目录复制的（Chromium 158）。
> 如果 QtWebEngine 升级后出现兼容问题，可以换用同版本 Chromium/Qt 自带的
> `vk_swiftshader.dll` 与 `vk_swiftshader_icd.json`，文件名保持一致即可。

## 构建时如何生效

`build.bat` 在 PyInstaller 构建完成后执行：

```
copy vendor\swiftshader\* _internal\PySide6\
```

QtWebEngine 会自动在 `QtWebEngineProcess.exe` 所在目录查找
`vk_swiftshader_icd.json`，无需设置 `VK_ICD_FILENAMES`。

## 运行参数

`main.py` 会自动追加：

```
--enable-unsafe-swiftshader --ignore-gpu-blocklist
```

若仍失败，启动前设置：

```
set REVERSE1999_FORCE_SOFTWARE_GL=1
```

强制使用 `--use-angle=swiftshader`。

## 注意

- 不要用 `--disable-gpu` 测试：它会关闭 GL，导致
  `Failed to create shared context for virtualization`，不是软件回退路径。
- 软件渲染会占用更多 CPU；210×260 的桌宠窗口通常可以接受。
