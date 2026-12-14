# RA/1.0 统一公共接口

以下逐字保存第四章正文。

```text
RA/1.0统一公共接口
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

本章为所有账号共同遵守的接口标准。
保存至handoff/B/CONTRACT.md。

A提供：

from ra_core import open_core

core = open_core(data_dir)

data_dir的类型为pathlib.Path。

core.call(op: str, payload: dict) -> dict
core.close() -> None

B提供：

from ra_engine import run

run(op: str, payload: dict, *, core_call, progress, cancelled) -> dict

C提供：

from ra_ui import create_window

create_window(*, core_call, engine_run, parent=None) -> QMainWindow

D负责创建唯一QApplication及依赖注入。

core_call是core.call。

engine_run的调用形式为：

engine_run(op, payload, *, progress, cancelled)

Account D将使用partial或等效方式注入core_call。

progress接收：

{"done":1,"total":10,"message":"正在处理"}

total允许为null。

cancelled为无参数函数，返回bool。

所有接口均为同步调用。
GUI负责将耗时工作放进后台线程。

所有公共数据必须为JSON可序列化数据。

成功返回：

{"ok":true,"data":{},"error":null}

失败返回：

{"ok":false,"data":null,"error":{"code":"INVALID","message":"中文错误信息","details":{}}}

统一错误码：

INVALID
NOT_FOUND
CONFLICT
DENIED
CANCELLED
UNAVAILABLE
INTERNAL

统一数据规范：

ID采用小写带连字符UUID字符串。
文件哈希采用小写SHA-256。
系统时间采用UTC ISO 8601，以Z结尾。
未知值使用null。
金钱和需要精确计算的数值使用十进制字符串。
货币与单位分别保存。
物理页码从1开始。
印刷页码使用字符串。
文字偏移按照Python Unicode码点计算，采用左闭右开区间。
所有字段使用snake_case。

历史日期统一为：

{"raw":"约1900年","calendar":"gregorian","lo":[1898,1,1],"hi":[1902,12,31],"precision":"approx"}

lo与hi为包含端点的公历日期。
允许为null。
使用天文纪年，公元前1年为0年。
保留原始历法和原始日期表达。

统一领域代码：

case
person
enterprise
history
news
tech
business
politics
religion
arts
thought
general

统一隐私级别：

L1 可公开处理的资料
L2 获得许可的个人研究资料
L3 私人资料
L4 高敏感资料

默认禁止向外部AI发送资料。
仅L1且具有明确外发授权的资料允许外部推理。

统一知识记录：

R={
"kind":"entity",
"id":"UUID",
"rev":1,
"fields":{
"title":"标题",
"domain":"history",
"status":"pending",
"links":[],
"attrs":{}
}
}

kind固定支持：

entity
event
relation
project
claim
evidence
note
metric
watch
hypothesis
conclusion

fields.title为必填字符串。
fields.domain使用统一领域代码。
fields.status允许pending、verified、disputed、rejected、archived。
fields.links为关联对象UUID数组。
fields.attrs保存专业扩展字段。

entity.attrs必须支持type、aliases。
event.attrs必须支持type、when、participants、place_id。
relation.attrs必须支持from_id、predicate、to_id、when。
claim.attrs必须支持statement、asserted_by。
evidence.attrs必须支持target_id、role、anchor。
note.attrs必须支持type、body。
metric.attrs必须支持name、value、unit、currency、period、reported_at、basis。
project、watch、hypothesis、conclusion使用attrs保存扩展数据。

entity.type至少支持：

person
organization
place
work
concept
technology
artwork
legal_instrument
case
family
school
industry
product

证据role统一支持：

direct_support
indirect_support
direct_refute
indirect_refute
partial
background
dependent
uncertain

引文定位K：

{"doc_id":"UUID","page":2,"text_rev":1,"start":5,"end":7}

文献元数据M：

{
"title":"书名",
"author":"作者",
"edition":"版本",
"lang":"zh",
"source":"来源说明或网址",
"public_at":null,
"level":"L2",
"allow_remote":false,
"labels":{"2":"十二"},
"extra":{}
}

其中public_at为历史日期对象或null。
labels表示物理页码到印刷页码的映射。

页面P：

{"page":1,"text":"原始文字","method":"native","quality":null,"boxes":[]}

method允许native、ocr、manual。
quality为0至1数值或null。
boxes允许为空数组。

统一分页列表L：

{"items":[],"total":0,"offset":0,"limit":50}

默认offset为0，默认limit为50，最大200。

A提供以下操作。

system.info
输入 {}
输出data含contract、version、features。

record.save
输入 {request_id,kind,id,expected_rev,fields}
输出data为 {record:R}

record.get
输入 {kind,id}
输出data为 {record:R}

record.list
输入 {kind,filters,offset,limit}
输出data为L，items是R数组。

document.commit
输入 {request_id,path,sha256,meta,pages}
其中path为文件路径字符串，meta为M，pages为P数组。
输出data为 {doc_id,duplicate,rev}

document.get
输入 {doc_id}
输出data为 {doc_id,meta,path,sha256,page_count,rev}

document.list
输入 {filters,offset,limit}
输出data为L，items使用document.get返回的记录结构。

document.page
输入 {doc_id,page,text_rev}
text_rev为null时获取最新版本。
输出data为 {doc_id,page,label,text,text_rev,method,quality,boxes}

document.revise
输入 {request_id,doc_id,page,expected_rev,text}
输出data为 {doc_id,page,text_rev}

search
输入 {q,mode,filters,offset,limit}
mode允许exact、all、any。
输出data为L。
items每项为 {doc_id,title,page,label,text_rev,start,end,snippet,anchor}

citation.resolve
输入为引文定位K。
输出data为 {anchor,text,title,label,path,sha256}

backup.create
输入 {request_id,dest}
输出data为 {archive,sha256}

backup.verify
输入 {archive}
输出data为 {valid,issues}

backup.restore
输入 {request_id,archive,new_dir}
输出data为 {restored,data_dir}

record.list至少支持：

domain、status、entity_type、linked_id、q

document.list及search至少支持：

doc_id、lang、level、as_of、author、title

as_of使用[Y,M,D]。
公众可获得时间未知的资料在严格历史现场模式下排除。

写操作使用UUID request_id。
新建record时id和expected_rev均为null。
更新record时必须匹配rev。
rev从1开始。

B即你自己，必须实现以下操作。

engine.info
输入 {}
输出data含contract、features。

document.ingest
输入 {request_id,path,meta,ocr}
ocr允许auto、always、never。
输出data为 {doc_id,duplicate,warnings}

document.ocr
输入 {path,pages,lang}
输出data为 {pages,warnings}
pages输入为物理页码数组，输出为P数组。

source.fetch
输入 {provider,query,options}
输出data为 {items,warnings}
items每项含title、url、source_id、meta。

research.extract
输入 {doc_id,pages,types}
输出data为 {candidates,warnings}
候选为 {kind,fields,anchors}。

research.ask
输入 {question,mode,filters,options}
mode允许local、open、primary、historical、verify、counter、cross。
输出data为 {answer,citations,warnings,coverage}
citations为K数组。

research.compare
输入 {left,right}
left和right为K。
输出data为 {diff,summary,warnings}。

research.analyze
输入 {type,record_ids,options}
输出data为 {columns,rows,summary,warnings}。
columns为字符串数组，rows为对象数组。

允许新增操作，但不得破坏现有契约。
所有新增操作必须写入EXTENSIONS.md。
缺少可选功能时返回UNAVAILABLE。

统一跨模块测试样本：

建立UTF-8文本文件contract_sample.txt。
文件内容由两个字符串使用一个真正的U+000C换页符连接。
第1页为“甲方与乙方”。
第2页为“张三查阅《公法》。”。
不包括外层引号及额外换行。

meta.labels设置为{"2":"十二"}。

搜索“公法”必须唯一命中第2页。
start为5，end为7。
citation.resolve必须返回“公法”。
文本修订后旧text_rev仍可解析。
```
