CREATE TABLE records(
 id TEXT PRIMARY KEY,kind TEXT NOT NULL, title TEXT NOT NULL,domain TEXT NOT NULL,status TEXT NOT NULL,
 entity_type TEXT, attrs TEXT NOT NULL CHECK(json_type(attrs)='object'), rev INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0,
 updated_at TEXT NOT NULL);
CREATE INDEX records_filter ON records(kind,domain,status,entity_type);
CREATE INDEX records_name ON records(kind,entity_type,title);
CREATE TABLE record_history(id TEXT REFERENCES records,rev INTEGER,status TEXT NOT NULL,fields TEXT NOT NULL CHECK(json_valid(fields)),action TEXT NOT NULL, at TEXT NOT NULL,PRIMARY KEY(id,rev));
CREATE TABLE record_links(src TEXT REFERENCES records,dst TEXT REFERENCES records,role TEXT,pos INTEGER,PRIMARY KEY(src,role,pos));
CREATE INDEX reverse_links ON record_links(dst,src);
CREATE TABLE entity_names(id TEXT REFERENCES records,name TEXT,key TEXT,role TEXT,PRIMARY KEY(id,role,name));
CREATE INDEX names_by_key ON entity_names(key,id);
CREATE TABLE entity_identifiers(id TEXT REFERENCES records,authority TEXT,identifier TEXT,PRIMARY KEY(id,authority,identifier));
CREATE INDEX authority_index ON entity_identifiers(authority,identifier);
CREATE TABLE historical_dates(id TEXT REFERENCES records,role TEXT,raw_date TEXT NOT NULL CHECK(json_valid(raw_date)),lo INTEGER,hi INTEGER,PRIMARY KEY(id,role));
CREATE INDEX dates_range ON historical_dates(role,lo,hi);
CREATE TABLE metric_observations(id TEXT REFERENCES records,rev INTEGER,name TEXT,value TEXT,unit TEXT,currency TEXT,period TEXT,reported_at TEXT,basis TEXT,PRIMARY KEY(id,rev));
CREATE INDEX metrics_by_period ON metric_observations(name,period);
CREATE TABLE citation_anchors(id TEXT,rev INTEGER,doc_id TEXT,page INTEGER,text_rev INTEGER,start INTEGER NOT NULL,end INTEGER NOT NULL CHECK(start>=0 AND end>start),
 PRIMARY KEY(id,rev), FOREIGN KEY(id,rev) REFERENCES record_history,FOREIGN KEY(doc_id,page,text_rev) REFERENCES page_text_versions);
CREATE INDEX anchors_doc ON citation_anchors(doc_id,page,text_rev);
CREATE TABLE evidence_links(id TEXT,rev INTEGER,target_id TEXT NOT NULL REFERENCES records,role TEXT NOT NULL,PRIMARY KEY(id,rev),FOREIGN KEY(id,rev) REFERENCES citation_anchors);
CREATE INDEX evidence_by_target ON evidence_links(target_id,role);
CREATE TABLE source_dependencies(id TEXT PRIMARY KEY,doc_id TEXT NOT NULL REFERENCES documents,parent_id TEXT REFERENCES documents,relation TEXT NOT NULL,at TEXT NOT NULL);
CREATE UNIQUE INDEX unique_source ON source_dependencies(doc_id,ifnull(parent_id,''),relation);
CREATE INDEX source_parent ON source_dependencies(parent_id);
CREATE TABLE review_queue(id TEXT PRIMARY KEY,target_id TEXT REFERENCES records,trigger_id TEXT REFERENCES records,trigger_rev INTEGER,reason TEXT NOT NULL,created_at TEXT NOT NULL,resolved_at TEXT,comment TEXT);
CREATE INDEX review_target ON review_queue(target_id,resolved_at);
CREATE TABLE identity_merges(id TEXT PRIMARY KEY,source_id TEXT REFERENCES records,target_id TEXT REFERENCES records,source_rev INTEGER,target_rev INTEGER,reason TEXT NOT NULL,created_at TEXT NOT NULL,undone_at TEXT);
CREATE UNIQUE INDEX merged_once ON identity_merges(source_id) WHERE undone_at IS NULL;
