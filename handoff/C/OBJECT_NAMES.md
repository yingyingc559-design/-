# 自动化定位

通过 workbench.tabs.currentWidget() 限定查找范围。Qt 标准文件对话框由平台接管。异步用例等待 jobs.busy() 为 false 后检查结果，并保留超时。

|区域|主要 objectName|
|---|---|
|主窗口|researchAtlasWindow，workspaceTabs，globalToolbar，navigationDock，navigationTree，inspectionDock，inspectorSummary，inspectorText，coverPreview，statusBar|
|全局操作|searchScope，globalQuery，globalSearch，taskProgress，openTasks|
|共用页面|pageTitle，pageFeedback，pageSize，pagePosition，previousPage，nextPage，exportPage|
|首页|homeImport，homeDocuments，homeClaims|
|图书馆|libraryTable，libraryCategories，library_title，library_author，library_as_of，library_lang，library_level，applyLibrary，openImport，openDocument，editMetadata|
|导入|addFiles，importOcr，ingestQueue，startImport，meta_title，meta_level，meta_labels|
|搜索|searchQuery，searchMode，searchResults，advancedSearch，runSearch，activeFilters，openSearchHit，search_as_of|
|阅读|readerSplit，physicalPage，prevPage，nextPage，pageIndex，pageThumbnail，readerFind，readerResults，pageText，originalImage，pageVersion，correctedText，ocrPage，revisePage|
|阅读操作|makeCitation，noteSelection，claimSelection，supportSelection，refuteSelection，readerKind，readerRelated，parallelText，witness0 至 witness3，compareTexts|
|对象列表|recordDomain，recordKind，recordStatus，entityType，noteType，recordQuery，recordLinked，recordFilter，recordsTable，newRecord，profileComparison，profileDate，compareProfile，termFilter，parallelPassages|
|编辑器|recordTitle，recordLinks，editDomain，editStatus，saveRecord，attr_ 加字段名，noteMarkdown，extraAttributes，relatedRecords，sessionHistory，fetchHistory，localDraft，serverRevision|
|证据与选择|evidenceTarget，evidenceStatus，filterEvidence，addEvidence，evidenceMatrix，matrixCounts，pickerKind，pickerQuery，pickerTable，chooseRecord|
|图形|atlasScene，visualQuery，visualType，visualDate，visualGroup，filterVisual，routeStart，routeEnd，sceneInfo|
|分析|analysisType，analysisIds，analysisOptions，runAnalysis，analysisTable，chartMode，chartX，chartY|
|AI 与来源|askMode，askDocument，askCutoff，askLevel，askQuestion，submitQuestion，cancelQuestion，askAnswer，askSources，sourceProvider，sourceQuery，fetchSources，extractDocument，extractPages，extractCandidates，sourceResults|
|系统|themeSelector，language，ocrLang，ocrMode，applySettings，taskTable，cancelTask，retryTask，diagnosticReport，backupPath，backupCreate，backupVerify，backupRestore，backupResult|
|报告|reportBody，exportReport|

同类标签可通过 page.key 区分。新草稿保存后改为 record 加 kind 及 UUID。
