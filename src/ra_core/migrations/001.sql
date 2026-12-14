CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, sha256 TEXT NOT NULL, applied_at TEXT NOT NULL);
CREATE TABLE idempotency_keys(request_id TEXT PRIMARY KEY, digest TEXT NOT NULL, result TEXT NOT NULL CHECK(json_valid(result)), at TEXT NOT NULL);
CREATE TABLE operation_log(seq INTEGER PRIMARY KEY, request_id TEXT, op TEXT NOT NULL, code TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE works(id TEXT PRIMARY KEY, title TEXT NOT NULL);
CREATE TABLE assets(sha256 TEXT PRIMARY KEY CHECK(length(sha256)=64), suffix TEXT NOT NULL, size INTEGER NOT NULL CHECK(size>=0), created_at TEXT NOT NULL);
CREATE TABLE documents(
 id TEXT PRIMARY KEY, work_id TEXT NOT NULL REFERENCES works, sha256 TEXT UNIQUE NOT NULL REFERENCES assets,
 title TEXT NOT NULL, author TEXT, edition TEXT, lang TEXT, source TEXT, doc_type TEXT NOT NULL,
 public_at TEXT CHECK(json_valid(public_at)), public_hi INTEGER, level TEXT NOT NULL CHECK(level IN ('L1','L2','L3','L4')),
 allow_remote INTEGER NOT NULL CHECK(allow_remote IN (0,1) AND (level='L1' OR allow_remote=0)),
 extra TEXT NOT NULL CHECK(json_type(extra)='object'), rev INTEGER NOT NULL CHECK(rev>0), created_at TEXT NOT NULL);
CREATE INDEX docs_time ON documents(public_hi);
CREATE INDEX docs_class ON documents(lang,level,doc_type);
CREATE INDEX docs_work ON documents(work_id,edition);
CREATE INDEX docs_author ON documents(author,title);
CREATE TABLE asset_sources(doc_id TEXT NOT NULL REFERENCES documents, source TEXT NOT NULL, first_seen TEXT NOT NULL, PRIMARY KEY(doc_id,source));
CREATE TABLE import_batches(request_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents, duplicate INTEGER NOT NULL, at TEXT NOT NULL);
CREATE TABLE pages(row_id INTEGER PRIMARY KEY,doc_id TEXT NOT NULL REFERENCES documents, page INTEGER NOT NULL CHECK(page>0), label TEXT, text_rev INTEGER NOT NULL,
 UNIQUE(doc_id,page),FOREIGN KEY(doc_id,page,text_rev) REFERENCES page_text_versions DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE page_text_versions(doc_id TEXT, page INTEGER, text_rev INTEGER NOT NULL CHECK(text_rev>0), text TEXT NOT NULL, method TEXT NOT NULL CHECK(method IN ('native','ocr','manual')), quality REAL CHECK(quality BETWEEN 0 AND 1), boxes TEXT NOT NULL CHECK(json_type(boxes)='array'), created_at TEXT NOT NULL,
 PRIMARY KEY(doc_id,page,text_rev), FOREIGN KEY(doc_id,page) REFERENCES pages(doc_id,page));
CREATE TABLE passages(doc_id TEXT,page INTEGER,text_rev INTEGER,paragraph INTEGER,start INTEGER,end INTEGER,PRIMARY KEY(doc_id,page,text_rev,paragraph),FOREIGN KEY(doc_id,page,text_rev) REFERENCES page_text_versions);
CREATE VIRTUAL TABLE page_fts USING fts5(grams, tokenize='ascii',detail=none, columnsize=0);
CREATE TABLE backup_history(request_id TEXT PRIMARY KEY, action TEXT NOT NULL, sha256 TEXT NOT NULL, at TEXT NOT NULL);
