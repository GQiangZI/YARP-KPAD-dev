# turner 上游更新测试

Recovery 源码固定到 [YARP 06dee256](https://github.com/TWRP-Test/android_bootable_recovery/commit/06dee2564f56ed0ab319686dfd3302d8ed06276d)。
这个提交已经包含 PR #42。构建日志记录完整 SHA，便于和旧版比较。

## 构建与实机基线

GitHub Actions 的源码构建先验证可编译性和镜像结构。默认关闭镜像上传。
实测的 v3.40-rc2 是混合镜像，其 MiTEE、Keystore2、Binder 兼容层、目录准备工具和
MTP/ADB 组合模式来自 `hybrid` 各阶段的重打包流程。当前源码构建没有接入这些阶段。
在基于新版核心的混合镜像完成集成前，RC2 继续作为对照。

## 混合镜像实机验收

| 项目 | 验收内容 |
| --- | --- |
| 刷新容量 | 连续刷新，检查完成后返回备份页。再检查备份取消后能否刷新 |
| Mount 与 OTG | 冷启动检查 Mount 列表，插入和拔出 U 盘后分别检查 Mount 和文件管理器 |
| 显示和触控 | 检查冷启动首帧、亮灭屏和触控坐标，记录图案页出现到首次可以滑动的时间 |
| Data 解密 | 使用原锁屏凭据解锁，打开已有内部存储文件 |
| ADB 与 MTP | 验证 ADB 单独连接、组合模式传输、关闭 MTP 后恢复 ADB |

Super 清理路径涉及动态分区和 OTA 快照，单独用可回退的测试设备验证安装流程。
