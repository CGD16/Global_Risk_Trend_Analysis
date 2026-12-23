from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from src.api.routes import health, llm, research
from src.publish.site import SITE_DIR

app = FastAPI(
    title="Global Risk Trend Analysis API",
    description="Agentic workflow for global risk research",
    version="0.1.0",
)

app.include_router(health.router)
app.include_router(llm.router)
app.include_router(research.router)
# The daily briefings; the folder is created by the first daily run.
app.mount("/site", StaticFiles(directory=SITE_DIR, html=True, check_dir=False), name="site")
