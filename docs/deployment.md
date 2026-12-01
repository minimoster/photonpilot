# 启动与部署

## 本机开发（已用于验收）

```bash
npm ci
npm run dev
```

启动器运行Go API、Pi Harness、Python demo Worker、Vite。默认API在127.0.0.1:8080，Harness在127.0.0.1:8090，网页在localhost:5173。生成的内部token不写入源码、不传入浏览器。

`.env.example`可复制为`.env`。`npm run doctor`检查本机软件和配置是否存在，不显示密钥。

前端通过Vite代理访问同源`/api`。`WEB_ORIGIN`控制Go允许的网页来源；自定义端口/域名时同步设置。前端开发服务器默认仅监听127.0.0.1；显式传入非回环`--host`必须先设置`API_TOKEN`，且只应通过受控开发网络访问。内部服务凭证不会传入Vite进程。

## 可选容器配置

仓库提供4个Dockerfile及`compose.yaml`。本次构建环境没有Docker，容器配置尚未经过实际镜像构建验收；默认的`npm run dev`路径已独立验证。

在本机`.env`设置三个互不相同的长随机值：`API_TOKEN`、`HARNESS_TOKEN`、`WORKER_TOKEN`，以及`WEB_ORIGIN=http://localhost:5173`。例如用Node生成值后在本机妥善保存：

```bash
node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('hex'))"
docker compose up --build
```

打开localhost:5173，在执行环境页面设置用户API_TOKEN。不要把HARNESS_TOKEN或WORKER_TOKEN填入网页。

API/Harness/Worker只在Compose内部网络通信，网页端口默认只绑定回环。该配置启动的是解析演示Worker；Lumerical工作站作为独立节点接入，见`lumerical-setup.md`。

默认Compose不发布8080端口，README中的远端8080示例用于单独部署的Go服务。远端工作站连接Compose时，可在操作者配置的SSH隧道中转发服务端回环5173到工作站本地端口，并将`CONTROL_PLANE_URL`设为该本地地址；Worker会经已有网页代理访问`/api/worker/*`。另一种部署是受控网络中的鉴权TLS反向代理。无论哪种方式，Worker仍使用独立`WORKER_TOKEN`，不要为接入直接公开未受保护的开发服务器。

## 生产化任务

- 使用实际身份系统与项目级访问控制替换共享API_TOKEN。
- 将单进程文件存储迁移到支持事务/租约的数据库，迁移资产到对象存储。
- 配置TLS、访问日志、审计、资源配额、备份和速率限制。
- 为执行器配置受限账户/沙箱、许可证限流与验证过的进程停止策略。
- 对Pi真实模型、Lumerical版本与PDK分别建立集成基准。

容器编排文件不构成上述生产能力已经完成的证明。
