# Security Policy / 安全政策

## Supported Versions / 支持版本

| Version / 版本 | Supported / 是否支持 |
| --- | --- |
| `1.3.x` | Yes / 支持 |
| `< 1.3.0` | Please upgrade to the latest release / 请升级至最新版本 |

## Reporting a Vulnerability / 漏洞上报

If you discover a security vulnerability in **DFUassistant** (for example, unsafe subprocess execution, privilege escalation in Linux packaging/udev rules, or Windows native runtime handling issues), please **do not open a public issue**.

如果您在 **DFUassistant** 中发现了安全漏洞（例如子进程执行风险、Linux 打包/udev 规则权限问题或 Windows 原生调用安全隐患），请**不要直接提交公开 Issue**。

Instead, please report it privately using **GitHub Private Vulnerability Reporting** via the **Security → Advisories → Report a vulnerability** tab of this repository.

请通过本仓库的 **Security → Advisories → Report a vulnerability**（GitHub 私有漏洞上报）私下提交详情，并尽量附带：

- Affected platform and version (Windows 10/11 or Linux distro, DFUassistant version)
- Reproduction steps or proof of concept
- Potential impact and suggested mitigation (if any)

We aim to acknowledge reports within 72 hours and coordinate a fix before public disclosure.

## Scope Reminder / 范围说明

DFUassistant is strictly a USB state monitor and guided DFU entry assistant. It does not flash firmware, erase devices, or replace system USB drivers.
