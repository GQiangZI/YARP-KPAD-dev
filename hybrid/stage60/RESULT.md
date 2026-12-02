# turner RC3 内置 Keystore2 测试结果

- 镜像 `turner-vendor_boot-v3.40-rc3-keystore-local-test.img`，SHA256 `5fe4d38e734ea4124c245b215a011ef474083bd7986d77482e0c62b6f65c38c1`。
- 2026-12-02 用户反馈 OK，并提供 Recovery 安装页照片，显示可浏览 `/sdcard/Download` 中已有目录。记录为能启动及内部存储目录可浏览。未单独记录文件内容读取或解锁耗时。
- 构建使用 `OS4.0.4.0.XAOCNXM` 的内置 Keystore2 和配套库。当前测试仍挂载原系统分区。系统不可用时的解密能力待专项验证。
