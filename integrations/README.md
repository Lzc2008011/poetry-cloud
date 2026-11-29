# 文心 Notion 导入器

导入器使用 Python 3.10+ 标准库。默认通过 Notion REST API 工作。04 原子知识映射见 [notion.authority.json](notion.authority.json)。映射复用 Name、Notes、Canonical Statement、Trigger Terms、Skills 五个现有属性。同步卡的 Notes 写入稳定 ID，Skills 指向 SKL-30。批次由清单字段选择。导入器只在此映射指定的原子知识库中写入页面。

## 输入

清单是 UTF-8 JSON。实际导入使用文心项目发布清单。最小字段格式如下，内容仅供说明。

```json
{
  "records": [
    {
      "id": "WENXIN-EXAMPLE",
      "target": "atomic_knowledge",
      "title": "文心导入示例",
      "body": "这一段是正文原文。",
      "batch": "example",
      "fields": {
        "canonical_statement": "可验证的摘要。",
        "trigger_terms": "文心、示例"
      },
      "relations": {
        "skills": ["SKL-30"]
      }
    }
  ]
}
```

- `id` 是跨运行稳定且唯一的 ASCII 标识，允许字母、数字、点、下划线、冒号、斜杠和连字符。使用同一个 ID 时，原页面属性、正文和关系必须与该清单一致。
- `body` 为原样核验的纯文本。文心卡正文用一段纯文本，长度不超过 900 个 Unicode 字符，便于连接器和 REST 两种写入方式互相验证。通用导入器每 900 字符生成一个普通段落块，保留原字符及换行。标题、格式标记、表格和子块应在清单之外另行管理。
- 通用映射可选 `checksum` 和 `batch` 两个 rich_text 属性。当设置 checksum 时，会额外写入规范化整条记录的 SHA-256。当前原子知识映射直接回读标题、稳定 ID、已映射属性、正文及关系。批次保留在清单，以 `--batch` 筛选。
- 关联写入受清单中声明的关系字段约束。目标可以通过另一个数据源的稳定 ID 或 `references` 中的固定页面 ID 解析。固定页面回读时校验所属数据源，映射也可定义 `identity` 来校验关系页面的属性。用当前映射导入需要 Notion 集成能读取 Skills 所在数据源和 SKL-30 页面。

## 运行

由环境注入拥有相应权限的 `NOTION_TOKEN`，将 `<manifest.json>` 替换成项目发布清单。下面是 Windows PowerShell 命令，均在项目根目录运行。把日志路径固定在同一个持久位置。三个模式共用该路径，日志的同级锁数据库使共用此路径的进程串行运行。

```powershell
$config = 'integrations/notion.authority.json'
$manifest = '<manifest.json>'
$journal = '<持续保存的本地目录>/wenxin-notion.sqlite'
python -B integrations/notion_import.py plan --config $config --manifest $manifest --journal $journal
python -B integrations/notion_import.py apply --config $config --manifest $manifest --journal $journal
python -B integrations/notion_import.py verify --config $config --manifest $manifest --journal $journal
python -B -m unittest discover -s integrations -v
```

- `plan` 读取映射、既有页面、正文和关系，逐记录报告 `would-create`、`would-repair`、`verified` 或 `error`。
- `apply` 先逐条识别或创建记录，再补齐本次清单所列关系和正文。完成后逐条回读核验。 `verify` 只读取远端，逐条校验已存在的页面。
- `--batch <名称>` 可加入任一命令。引用其他批次的关系要求该目标页面已经存在。要将其作为同一次写入处理时，可在清单中包含两端并省略批次筛选。
- 命令输出 JSON。进程退出码 0 表示本模式成功，1 表示至少一条记录出错，2 表示配置、启动或整批前置校验出错。成功验证的记录输出 Notion 页面 ID；保留 verify 输出可作为回读回执。
- 如需自定义传输，传入 `--adapter 包.模块:工厂`。工厂接收解析后的配置并返回对象，提供 `request(method, path, payload=None, *, mutation=False)`，遵循 Notion REST 的路径和返回 JSON 结构。明确拒绝使用 `ImportErrorDetail`，无法确认提交状态的写入使用 `UncertainWrite`；适配器自行提供限速和只读重试。

## 中断恢复

始终保留原清单、映射和 SQLite 日志。使用相同路径重新运行 `apply`。明确拒绝的步骤可复跑。创建已提交而回执丢失时，工具从同一稳定 ID 找回页面。正文追加已提交而回执丢失时，工具核对可见正文前缀和日志中的预期块数，再从下一批继续。断点续写只能追加已验证前缀后的正文，或填写尚为空的关系。

如果输出 `previous create outcome unresolved` 或 `previous body append unresolved`，等待 Notion 同步完成后重新读。仍无法观察到对应页面或正文后缀时，在 Notion 中核实相关稳定 ID 和正文块，明确确认预期写入缺失后，以同一清单运行 `apply --retry-confirmed-absent <ID>`。参数可重复。避免其他写入者同时编辑本批次页面。Notion 无原子唯一性约束，日志锁仅覆盖共用该日志的进程。出现同标题、重复稳定 ID、已核验页面移除内容或远端内容冲突时，应定位冲突页面并决定取舍。导入器会保留远端页面，并以错误退出。

API 对照文档见 [查询数据源](https://developers.notion.com/reference/query-a-data-source)、[页面属性回读](https://developers.notion.com/reference/retrieve-a-page-property) 和 [请求限制](https://developers.notion.com/reference/request-limits)。
