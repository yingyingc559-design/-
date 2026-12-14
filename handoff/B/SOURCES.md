# 公开来源与网络配置

`source.fetch` 为只读预览。无批量下载、抓取正文、自动入库、脚本执行或重定向。默认不联网。允许访问时，宿主先设置 `RA_NETWORK=1`，每次请求还要 `options.network=true`。不要把私密检索词或凭据放入 query。调用前核对管辖地、接口条款、版权和数据许可。检索到元数据不代表获准转载全文。

~~~python
preview = invoke("source.fetch", {"provider":"crossref","query":"history",
    "options":{"network":True,"page":1,"limit":5,"retries":1,
               "timeout_s":12,"interval_s":1,"cache_s":3600,
               "seen":[],"since":"1900-01-01"}})
~~~

page 从 1 开始，limit 为 1 至 50，缺省 10。返回 title、url、source_id、meta。meta 含 provider、access、retrieved_at、coverage（源方日期或时间表达）、lang、license，未知为 null。它是来源预览元数据，导入前应人工转换为 M。seen 是此提供方已处理的字符串 source_id 数组，页内再次去重。since 按日期字符串前十位过滤，没有完整日期的记录可能被排除，增量以 seen 为准。分页不自动遍历。使用公共联系邮箱时设置 RA_CONTACT。认证仅从环境读取。

| provider | 上游和查询规则 |
|---|---|
| gutenberg | [Gutendex](https://gutendex.com/) 搜索 Project Gutenberg 书目，回链原书号。每页为上游原生页，limit 截取本页 |
| openalex | [Works](https://developers.openalex.org/) 全文关键词。若上游要求，提供 RA_OPENALEX_KEY |
| crossref | [Works](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) query，DOI 为来源 ID |
| wikidata | [wbsearchentities](https://www.wikidata.org/w/api.php) 关键词，options.lang 缺省 zh。遵守该路径 robots 策略 |
| sec | [SEC submissions](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) 1 至 10 位数字 CIK，必须配置真实 RA_CONTACT。查询 recent 披露，按 accession 去重，本地切页 |
| rss、atom | query 填公开 HTTPS 订阅地址，或以 options.url 覆盖。静态解析 XML、条目内相对链接，按 feed 当前可见条目切页 |
| archive | [Internet Archive](https://archive.org/advancedsearch.php) 高级检索表达式 |
| loc | [Library of Congress](https://www.loc.gov/apis/) 检索词 |
| europeana | [Europeana](https://pro.europeana.eu/page/apis) 检索词，需 RA_EUROPEANA_KEY |
| worldbank | [Indicators](https://datahelpdesk.worldbank.org/knowledgebase/topics/125589) 指标代码，例如 SP.POP.TOTL。options.country 为国家代码或 all |
| arxiv | [arXiv](https://info.arxiv.org/help/api/index.html) all 关键词，至少 3 秒间隔 |
| courtlistener | [CourtListener](https://www.courtlistener.com/help/api/) opinions，需 RA_COURTLISTENER_TOKEN，按上游页截取 |
| met、artic | [The Met](https://metmuseum.github.io/) 按返回对象编号本地切页，标题为馆名与编号；[芝加哥艺术博物馆](https://api.artic.edu/docs/) 检索作品目录 |
| custom | 由管理员提供的公开 HTTPS JSON 目录，可接授权古籍或公共统计接口 |

### 自定义目录

`RA_SOURCE_CONFIG` 指向本地 UTF-8 JSON。禁止在该文件放凭据。endpoint 必须无查询串。query、page、limit 为该接口的参数名称。items 和 fields 的值是以点分隔的 JSON 键或数组索引。最少需能取得 id、title、url。

~~~json
{"name":"已授权目录","endpoint":"https://example.org/search","query":"q","page":"page","limit":"limit","items":"results.books","fields":{"id":"identifier","title":"labels.0","url":"link","date":"published","lang":"language","license":"rights"}}
~~~

上例域名仅说明格式。配置实际获准端点后调用 `invoke("source.fetch",dict(provider="custom",query="史记",options={"network":True}))`。

### 访问与故障

仅允许 HTTPS 443，拒绝本地、保留地址和嵌入凭据。先读 robots，缓存 1 小时，遵守禁止路径、延迟和速率。订阅地址应来自用户信任的目录，网络隔离仍须由宿主保证。默认同进程每主机最少间隔 1 秒，interval_s 只能加长。请勿并行启动多个采集进程。HTTP 429 记录 Retry-After 并停止，等待期持久化。401、403、451 返回 DENIED。其他网络故障返回 UNAVAILABLE，5xx 或连接故障最多重试 3 次，退避等待。超时按次 1 至 60 秒，外层还有任务总时限。响应上限 8 MB，robots 上限 512 KB。

RA_STATE_DIR 下 source-* 为预览 JSON 缓存，cache_s 为 0 至 604800 秒，默认 3600。有效缓存可离线命中并明确提示。source-errors.jsonl 仅记时间、提供方、错误码与原因。实际通断及验证边界见 TEST_REPORT。
