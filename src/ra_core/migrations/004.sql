CREATE TABLE bookmarks(id TEXT PRIMARY KEY,doc_id TEXT NOT NULL,page INTEGER NOT NULL,text_rev INTEGER NOT NULL,
 start INTEGER NOT NULL,end INTEGER NOT NULL CHECK(start>=0 AND end>start),memo TEXT,created_at TEXT NOT NULL,
 FOREIGN KEY(doc_id,page,text_rev) REFERENCES page_text_versions);
CREATE INDEX bookmark_doc ON bookmarks(doc_id,page,text_rev);
