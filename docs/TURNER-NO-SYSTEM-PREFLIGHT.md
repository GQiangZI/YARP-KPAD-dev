# turner 不挂载 system 前置审计

基线为实测可浏览内部存储的内置 Keystore2 RC3，SHA256
`5fe4d38e734ea4124c245b215a011ef474083bd7986d77482e0c62b6f65c38c1`。
审计直接读取两段 ramdisk，并核对已提取的 OS4.0.4.0.XAOCNXM 原厂 system 文件。

| 项目 | 现状 |
| --- | --- |
| Keystore2 二进制与私有库 | 已由 Recovery 挂载的 ramdisk 提供。其启动器已移除 /mnt/system 下的库搜索路径。 |
| Keystore2 SELinux key contexts | 原厂文件为 1,552 字节，当前镜像未内置，setup 会从已挂载的 system 创建链接。原厂 SHA256 为 `c025e4526743adebaab3c473c793d418238dcc316fe39c4738ca0c4b56f3bf47`。 |
| i18n | 内置 ICU 共享库，未找到独立的 ICU 数据文件。当前 setup 仍尝试从 system 的 i18n APEX 准备运行环境。需要实测哪些启动和解密操作实际读取 ICU 数据。 |
| 厂商服务 | tee-supplicant 明确把 /mnt/system/system/lib64 放进搜索路径。MiTEE 和触控还需要检查实际加载的库，不能只根据搜索路径认定每个库均被使用。 |
| 版本资料 | setup 从 system 的 build.prop 读取发行版和补丁信息。跳过挂载须用可验证的匹配固件信息供给现有检查。 |

镜像还剩 2,047,424 字节。原厂 ICU 78 数据文件原始大小 30,533,808 字节，
独立压缩实测 legacy LZ4 HC9 仍需 13,411,894 字节，XZ preset 6 需 7,311,264 字节。
这些数字给出了整体内置该数据文件的预算，尚未证明凭据流程一定需要完整文件。

后续先在实机记录服务实际加载路径及是否读 ICU 数据，再决定可以收进 ramdisk 的最小范围。
本次只做前置审计，未改动现有镜像。
