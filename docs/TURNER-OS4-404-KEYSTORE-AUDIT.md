# turner RC3 自包含解密第一阶段审计

基线是 RC3 A，SHA256 `4a558c8ed44dc30b10f5f4ca7b66f6e3e3380aeeef803eff03b865938ed61786`。原厂输入取自 turner 中国版 `OS4.0.4.0.XAOCNXM` 全量 OTA。只读取所需 OTA 范围，逐项校验操作数据并核对重建分区的 SHA256 与 OTA manifest 一致。

| 输入 | SHA256 |
| --- | --- |
| system | `a5dce583fe5580ab873182bdc80c60eb9801ad24a32bee6fe97a704d3db9690e` |
| system_ext | `10be985eada64768f3a5a8b34c1215a7cfde5d53b01cdf86760f22cd10dcfa2e` |
| 原厂 Keystore2 | `d03088ea6163bad9abae09e0e1cd35b542e3b1f6774161e0378c5a968b951e28` |

## 结果

- 当前启动器使用 `/mnt/system/system/bin/keystore2`。镜像留有旧 Keystore2，其内容与这版原厂二进制不同。换回旧文件会改变测试基线。
- 本次递归枚举 Keystore2 的 DT_NEEDED，覆盖服务本体和 54 个库。原厂组件来自 system、system_ext 和 i18n APEX。MiSight 的 `libmisight.so` 在 system_ext。
- 使用 RC3 现有 Binder、基础库和 preloads 时，强导入的未解析名称集合为空。这只核对了符号名，独立进程的链接器、符号版本、dlopen、ICU 数据及运行权限仍需验证。原厂 runtime APEX 的 libc、libm、libdl 与此估算中沿用的 RC3 版本不同。
- 用既有 LZ4 和 CPIO 打包器，仅在内存试压缩新版 Keystore2 与需要拷入的库。新增的压缩占用为 6,167,095 字节，超过当前 5,299,648 字节余量约 867,447 字节。该估算还没计入完整运行时资源和对齐开销。
- 没有生成测试镜像。RC3 仍作为后续对照。

## 后续验收

先找到能够回收的 ramdisk 空间，并审计候选复用库的符号版本和运行时文件。首次实机试验只让 Keystore2 使用内置路径，原有 TEE 和触控继续使用原厂运行依赖。成功后再验证整个 Recovery 在不挂载 system 的情况下能否用原凭据读取已存在的 CE 文件。此阶段目标不包括脱离 vendor、odm。
