# start file for SpotiLink-worker.exe
import sys

from app.core import fresh

if "--update" in sys.argv:
    fresh.download()
else:
    fresh.use_newest()
    from app.core.worker import main

    main()
