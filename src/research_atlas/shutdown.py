def drain(window):
    window.jobs.shutdown()
    window.jobs.pool.waitForDone()
    window.settings.sync()
