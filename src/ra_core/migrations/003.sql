CREATE TABLE dictionary(term TEXT NOT NULL,variant TEXT NOT NULL,PRIMARY KEY(term,variant));
CREATE INDEX variant_lookup ON dictionary(variant,term);
CREATE INDEX import_trace ON import_batches(doc_id,at);
CREATE INDEX audit_request ON operation_log(request_id);
