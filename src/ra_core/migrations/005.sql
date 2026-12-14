CREATE TABLE privacy_history(doc_id TEXT REFERENCES documents,rev INTEGER,previous_level TEXT,previous_allow_remote INTEGER,level TEXT NOT NULL,allow_remote INTEGER NOT NULL,reason TEXT NOT NULL,at TEXT NOT NULL,PRIMARY KEY(doc_id,rev));
INSERT INTO privacy_history SELECT id,rev,NULL,NULL,level,allow_remote,'升级时的权限快照',created_at FROM documents;
CREATE TABLE source_retractions(id TEXT PRIMARY KEY,doc_id TEXT REFERENCES documents,parent_id TEXT REFERENCES documents,relation TEXT,at TEXT,reason TEXT NOT NULL,retracted_at TEXT NOT NULL);
